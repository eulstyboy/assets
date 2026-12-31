package fr.eulst.detecteur

import java.net.ServerSocket
import kotlin.concurrent.thread
import org.junit.Assert.*
import org.junit.Test

class ScanTest {
    private fun serve(reply: String) = ServerSocket(0).also { s ->
        thread(isDaemon = true) {
            while (!s.isClosed) runCatching {
                s.accept().use { c ->
                    c.soTimeout = 500
                    runCatching { c.getInputStream().read(ByteArray(2048)) }
                    c.getOutputStream().write(reply.toByteArray())
                }
            }
        }
    }

    private fun scan(vararg servers: ServerSocket): Device {
        val sc = Scanner("10.0.0.9", null, listOf("127.0.0.1"), servers.map { it.localPort }, multicast = false)
        sc.discover {}
        return sc.scanPorts {}.first { it.ip == "127.0.0.1" }
    }

    @Test fun `flux RTSP reel detecte`() {
        val d = scan(serve("RTSP/1.0 200 OK\r\nCSeq: 1\r\nServer: Test\r\n\r\n"))
        assertTrue(d.rtsp)
        assertEquals(Level.CAMERA, Rules.judge(d).level)
    }

    @Test fun `page web de marque detectee et page banale non`() {
        val cam = scan(serve("HTTP/1.0 401 No\r\nWWW-Authenticate: Digest realm=\"Hikvision\"\r\n\r\n"))
        assertEquals(Level.CAMERA, Rules.judge(cam).level)
        val printer = scan(serve("HTTP/1.0 200 OK\r\nServer: HP\r\n\r\n<title>LaserJet</title>"))
        assertEquals(Level.OK, Rules.judge(printer).level)
    }

    @Test fun `port ferme donne un appareil sans port`() {
        val s = ServerSocket(0); s.close()
        assertTrue(scan(s).openPorts.isEmpty())
    }

    @Test fun `la box avec RTSP reste a verifier`() {
        val d = Device("192.168.1.254").apply { isGateway = true; rtsp = true; openPorts += 554 }
        assertEquals(Level.SUSPECT, Rules.judge(d).level)
    }

    @Test fun `onvif camera oui, windows non`() {
        val pc = Device("a").also { Scanner.onvifReply(it, "<d:Types>wsdp:Device pub:Computer</d:Types>") }
        assertFalse(pc.onvif)
        val cam = Device("b").also {
            Scanner.onvifReply(it, "<d:Types>dn:NetworkVideoTransmitter</d:Types><d:Scopes>onvif://www.onvif.org/name/Dahua%20IPC</d:Scopes>")
        }
        assertTrue(cam.onvif)
        assertTrue("Dahua IPC" in cam.clues)
    }

    @Test fun `noms de wifi`() {
        listOf("IPC-1234", "IPC365_AB", "HD WiFi Cam", "HDWiFiCam-88", "Cam", "CAM_0021", "Camera salon", "Reolink-9", "SmartLife-12AB")
            .forEach { assertEquals(it, Level.SUSPECT, Rules.judgeWifi(it, null).level) }
        listOf("Livebox-1A2B", "Freebox-Camille", "Campus", "Camping du Lac", "SFR_1234", "")
            .forEach { assertEquals(it, Level.OK, Rules.judgeWifi(it, null).level) }
    }

    @Test fun `sous reseau et mdns`() {
        val h = Scanner.subnet24("192.168.1.26")
        assertEquals(254, h.size); assertEquals("192.168.1.1", h.first())
        // Une réponse PTR avec pointeur de compression
        val q = Mdns.query(listOf("_rtsp._tcp.local"))
        q[7] = 1
        val rdata = byteArrayOf(5) + "Salon".toByteArray() + byteArrayOf(0xC0.toByte(), 12)
        val msg = q + byteArrayOf(0xC0.toByte(), 12, 0, 12, 0, 1, 0, 0, 0, 9, 0, rdata.size.toByte()) + rdata
        assertEquals(setOf("Salon._rtsp._tcp"), Mdns.names(msg))
        Mdns.names(msg.copyOf(msg.size - 4)) // tronqué : ne plante pas
    }

    @Test fun `fabricant par adresse MAC`() {
        val line = javaClass.getResource("/oui-cameras.txt")!!.readText().lines().first { "Hikvision" in it }
        val oui = line.take(6).chunked(2).joinToString(":").lowercase()
        assertEquals("Hikvision", Oui.vendor("$oui:01:02:03"))
        assertNull(Oui.vendor("00:00:00:00:00:00")); assertNull(Oui.vendor(null))
    }
}
