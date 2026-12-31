package fr.eulst.detecteur

import java.io.ByteArrayOutputStream
import java.io.InputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import java.security.SecureRandom
import java.security.cert.X509Certificate
import java.util.concurrent.Callable
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicInteger
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager

/** Équivalent Android des scans nmap de la vidéo. N'essaie aucun mot de passe. */
class Scanner(
    private val selfIp: String,
    private val gateway: String?,
    private val targets: List<String> = subnet24(selfIp),
    private val ports: List<Int> = Rules.PORTS,
    private val multicast: Boolean = true,
) {
    private val devices = ConcurrentHashMap<String, Device>()

    private fun device(ip: String) = devices.computeIfAbsent(ip) {
        Device(it).apply { isSelf = it == selfIp; isGateway = it == gateway }
    }
    private fun clue(ip: String, text: String?) {
        val t = text?.replace(Regex("\\s+"), " ")?.trim().orEmpty()
        if (t.isNotEmpty()) device(ip).let { synchronized(it) { it.clues += t.take(200) } }
    }
    private fun sorted() = devices.values.sortedBy { it.ip.substringAfterLast('.').toIntOrNull() ?: 0 }

    /** Étape 2 (nmap -sn) : qui est connecté ? */
    fun discover(progress: (Int) -> Unit): List<Device> {
        device(selfIp)
        val multicastJobs = if (!multicast) emptyList() else listOf<() -> Unit>(::ssdp, ::onvif, ::mdns)
        val threads = multicastJobs.map { job -> Thread { runCatching(job) }.apply { start() } }
        forAll(targets, progress) { ip ->
            if (runCatching { InetAddress.getByName(ip).isReachable(700) }.getOrDefault(false)) device(ip)
        }
        threads.forEach { it.join() }
        return sorted()
    }

    /** Étape 3 (nmap -sV --open -p ...) : ports vidéo, puis identification. */
    fun scanPorts(progress: (Int) -> Unit): List<Device> {
        // Toutes les adresses, pas seulement celles vues à l'étape 2 : une caméra peut ignorer le ping.
        val jobs = ports.flatMap { p -> targets.filter { it != selfIp }.map { it to p } }
        forAll(jobs, { progress(it * 8 / 10) }) { (ip, port) ->
            try {
                Socket().use { it.connect(InetSocketAddress(ip, port), 800) }
                device(ip).let { synchronized(it) { it.openPorts += port } }
            } catch (e: Exception) {
                // « Refusé » veut dire que quelqu'un a répondu : l'appareil existe.
                if (e.message?.contains("refused", true) == true) device(ip)
            }
        }
        val open = devices.values.flatMap { d -> d.openPorts.toList().map { d.ip to it } }
        forAll(open, { progress(80 + it / 5) }) { (ip, port) -> runCatching { identify(ip, port) } }
        return sorted()
    }

    private fun identify(ip: String, port: Int) {
        when (port) {
            1935, 34567, 37777 -> return
            443 -> {
                tls(ip, port).use { s ->
                    clue(ip, (s.session.peerCertificates.firstOrNull() as? X509Certificate)?.subjectX500Principal?.name)
                    clue(ip, httpClue(exchange(s, httpGet(ip))))
                }
            }
            else -> {
                if (port == 554 || port == 8554 || port !in listOf(80, 8000, 8080)) {
                    val r = open(ip, port).use { exchange(it, "OPTIONS rtsp://$ip:$port/ RTSP/1.0\r\nCSeq: 1\r\n\r\n") }
                    if (r.startsWith("RTSP/")) {
                        device(ip).rtsp = true
                        clue(ip, header(r, "Server"))
                        return
                    }
                }
                clue(ip, httpClue(open(ip, port).use { exchange(it, httpGet(ip)) }))
            }
        }
    }

    private fun open(ip: String, port: Int) = Socket().apply {
        soTimeout = 2000
        connect(InetSocketAddress(ip, port), 1500)
    }

    private fun tls(ip: String, port: Int): javax.net.ssl.SSLSocket {
        val ssl = SSL.socketFactory.createSocket(open(ip, port), ip, port, true) as javax.net.ssl.SSLSocket
        ssl.startHandshake()
        return ssl
    }

    private fun httpGet(ip: String) = "GET / HTTP/1.0\r\nHost: $ip\r\nConnection: close\r\n\r\n"

    private fun exchange(s: Socket, request: String): String {
        s.getOutputStream().apply { write(request.toByteArray()); flush() }
        return readSome(s.getInputStream(), request.startsWith("OPTIONS"))
    }

    private fun readSome(input: InputStream, headersOnly: Boolean): String {
        val out = ByteArrayOutputStream()
        val buf = ByteArray(4096)
        val end = System.nanoTime() + 3_000_000_000L
        try {
            while (out.size() < 16_384 && System.nanoTime() < end) {
                val n = input.read(buf)
                if (n < 0) break
                out.write(buf, 0, n)
                if (headersOnly && out.toString("ISO-8859-1").contains("\r\n\r\n")) break
            }
        } catch (_: SocketTimeoutException) {
        }
        return out.toString("UTF-8")
    }

    private fun udp(group: String, port: Int, payload: ByteArray, onReply: (String, ByteArray) -> Unit) {
        DatagramSocket().use { s ->
            s.soTimeout = 500
            val packet = DatagramPacket(payload, payload.size, InetAddress.getByName(group), port)
            val end = System.nanoTime() + 4_000_000_000L
            var sent = 0
            while (System.nanoTime() < end) {
                if (sent < 3) { s.send(packet); sent++ }
                val r = DatagramPacket(ByteArray(9000), 9000)
                try {
                    s.receive(r)
                } catch (_: SocketTimeoutException) {
                    continue
                }
                val ip = r.address.hostAddress ?: continue
                if (ip in targets) runCatching { onReply(ip, r.data.copyOf(r.length)) }
            }
        }
    }

    private fun ssdp() = udp(
        "239.255.255.250", 1900,
        "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\nST: ssdp:all\r\n\r\n".toByteArray()
    ) { ip, data ->
        val text = String(data)
        clue(ip, header(text, "SERVER"))
        clue(ip, header(text, "ST")?.takeIf { it.startsWith("urn:") })
    }

    private fun onvif() = udp(
        "239.255.255.250", 3702,
        """<?xml version="1.0" encoding="UTF-8"?><e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:dn="http://www.onvif.org/ver10/network/wsdl"><e:Header><w:MessageID>uuid:${java.util.UUID.randomUUID()}</w:MessageID><w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To><w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header><e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>""".toByteArray()
    ) { ip, data -> onvifReply(device(ip), String(data)) }

    private fun mdns() = udp("224.0.0.251", 5353, Mdns.query(MDNS_TYPES)) { ip, data ->
        device(ip)
        Mdns.names(data).forEach { clue(ip, it) }
    }

    companion object {
        private val MDNS_TYPES = listOf(
            "_services._dns-sd._udp", "_rtsp._tcp", "_axis-video._tcp", "_hap._tcp", "_http._tcp",
            "_googlecast._tcp", "_airplay._tcp", "_ipp._tcp", "_device-info._tcp"
        ).map { "$it.local" }

        // Certificats auto-signés des appareils locaux : on les lit pour identifier, rien de secret n'est envoyé.
        private val SSL: SSLContext by lazy {
            SSLContext.getInstance("TLS").apply {
                init(null, arrayOf(object : X509TrustManager {
                    override fun checkClientTrusted(c: Array<out X509Certificate>?, a: String?) = Unit
                    override fun checkServerTrusted(c: Array<out X509Certificate>?, a: String?) = Unit
                    override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
                }), SecureRandom())
            }
        }

        /** Étape 1 : 192.168.1.26 -> 192.168.1.0/24, soit .1 à .254. */
        fun subnet24(ip: String) = (1..254).map { ip.substringBeforeLast('.') + "." + it }

        fun header(response: String, name: String) =
            Regex("(?im)^$name:[ \\t]*([^\\r\\n]+)").find(response)?.groupValues?.get(1)?.trim()

        fun httpClue(r: String): String? {
            if (!r.startsWith("HTTP/")) return null
            return listOfNotNull(
                header(r, "Server"),
                header(r, "WWW-Authenticate"),
                header(r, "Location"),
                Regex("(?is)<title[^>]*>(.*?)</title>").find(r)?.groupValues?.get(1),
            ).joinToString(" | ").ifEmpty { "Page web sans nom" }
        }

        /** Windows et certaines imprimantes répondent à WS-Discovery : on exige le type caméra. */
        fun onvifReply(d: Device, xml: String) {
            if (xml.contains("NetworkVideoTransmitter") || xml.contains("onvif://", true)) d.onvif = true
            Regex("onvif://www\\.onvif\\.org/(?:name|hardware)/([^\\s<]+)").findAll(xml).forEach {
                synchronized(d) { d.clues += it.groupValues[1].replace("%20", " ") }
            }
        }

        private fun <T> forAll(items: List<T>, progress: (Int) -> Unit, work: (T) -> Unit) {
            if (items.isEmpty()) return progress(100)
            val pool = Executors.newFixedThreadPool(96)
            val done = AtomicInteger()
            try {
                pool.invokeAll(items.map { item ->
                    Callable { runCatching { work(item) }; progress(done.incrementAndGet() * 100 / items.size) }
                })
            } finally {
                pool.shutdownNow()
            }
        }
    }
}

/** Juste assez de DNS multicast pour lire les noms annoncés par les appareils. */
object Mdns {
    fun query(names: List<String>): ByteArray {
        val out = ByteArrayOutputStream()
        out.write(byteArrayOf(0, 0, 0, 0, 0, names.size.toByte(), 0, 0, 0, 0, 0, 0))
        for (n in names) {
            n.split('.').forEach { out.write(it.length); out.write(it.toByteArray()) }
            out.write(byteArrayOf(0, 0, 12, 0x80.toByte(), 1)) // PTR, réponse directe demandée
        }
        return out.toByteArray()
    }

    fun names(b: ByteArray): Set<String> {
        val found = linkedSetOf<String>()
        fun u16(i: Int) = (b[i].toInt() and 255 shl 8) or (b[i + 1].toInt() and 255)
        fun name(start: Int): Pair<String, Int> {
            var i = start
            var next = -1
            var hops = 0
            val parts = mutableListOf<String>()
            while (true) {
                val len = b[i].toInt() and 255
                if (len == 0) { i++; break }
                if (len >= 192) {
                    if (next < 0) next = i + 2
                    if (++hops > 20) break
                    i = u16(i) and 0x3FFF
                } else {
                    parts += String(b, i + 1, len)
                    i += len + 1
                }
            }
            return parts.joinToString(".") to (if (next >= 0) next else i)
        }
        try {
            var i = 12
            repeat(u16(4)) { i = name(i).second + 4 }
            repeat(u16(6) + u16(8) + u16(10)) {
                val (owner, after) = name(i)
                val type = u16(after)
                val len = u16(after + 8)
                val data = after + 10
                when (type) {
                    12 -> found += name(data).first
                    1, 33 -> found += owner
                    16 -> {
                        var t = data
                        while (t < data + len) {
                            val l = b[t].toInt() and 255
                            val s = String(b, t + 1, l)
                            if (Regex("(?i)^(md|model|fn|manufacturer|mfg|ty)=.+").matches(s)) found += s
                            t += l + 1
                        }
                    }
                }
                i = data + len
            }
        } catch (_: IndexOutOfBoundsException) {
            // Paquet tronqué ou invalide : on garde ce qui a été lu.
        }
        return found.map { it.removeSuffix(".local") }.toSet()
    }
}
