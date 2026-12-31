package fr.eulst.detecteur

enum class Level { CAMERA, SUSPECT, UNKNOWN, OK }

data class Verdict(val level: Level, val reasons: List<String>)

/** Ce que le scan a appris d'une adresse du réseau. */
class Device(val ip: String) {
    val openPorts = sortedSetOf<Int>()
    /** Textes annoncés par l'appareil : bannières, titres de page, noms mDNS... */
    val clues = linkedSetOf<String>()
    var rtsp = false
    var onvif = false
    var isGateway = false
    var isSelf = false
}

object Rules {
    /** Mêmes ports que la commande nmap de la vidéo. */
    val PORTS = listOf(80, 443, 554, 1935, 8000, 8080, 8554, 34567, 37777)

    private val CAMERA_BRANDS = listOf(
        "hikvision", "dahua", "reolink", "ezviz", "foscam", "amcrest", "wyze", "imou", "vstarcam",
        "xmeye", "xiongmai", "arlo", "uniview", "hanwha", "vivotek", "mobotix", "lorex", "annke",
        "wansview", "eufycam", "blink camera", "axis communications", "yi technology",
    )
    /** Marques qui font aussi des prises, ampoules, etc. : indice, pas preuve. */
    private val MIXED_BRANDS = listOf("tuya", "smartlife", "smart life", "tapo", "eufy", "netatmo", "aqara")
    private val CAMERA_WORDS = Regex(
        "(?<![a-z])(ip ?camera|ipcam|webcam|network ?camera|netcam|netwave|goahead-webs|onvif|surveillance|nvr|dvr|_axis-video|camera|caméra)(?![a-z])"
    )

    fun find(brands: List<String>, text: String): String? {
        val t = text.lowercase()
        return brands.firstOrNull { Regex("(?<![a-z])" + Regex.escape(it) + "(?![a-z])").containsMatchIn(t) }
    }
    fun cameraBrand(text: String) = find(CAMERA_BRANDS, text)
    fun mixedBrand(text: String) = find(MIXED_BRANDS, text)

    fun judge(d: Device): Verdict {
        if (d.isSelf) return Verdict(Level.OK, listOf("Ton téléphone"))
        val strong = mutableListOf<String>()
        val weak = mutableListOf<String>()
        val text = d.clues.joinToString(" \n ")
        if (d.onvif) strong += "Répond au protocole ONVIF, réservé à la vidéosurveillance"
        cameraBrand(text)?.let { strong += "Marque de caméra : $it" }
        // Certaines box (Freebox...) ont un port 554 pour la télévision.
        if (d.rtsp) (if (d.isGateway) weak else strong) += "Serveur de flux vidéo (RTSP) actif"
        else if (554 in d.openPorts || 8554 in d.openPorts) weak += "Port de flux vidéo ouvert (554/8554)"
        if (37777 in d.openPorts) weak += "Port 37777 ouvert, typique de Dahua"
        if (34567 in d.openPorts) weak += "Port 34567 ouvert, typique des caméras XMEye"
        if (1935 in d.openPorts) weak += "Port 1935 ouvert (diffusion vidéo RTMP)"
        mixedBrand(text)?.let { weak += "Marque d'objets connectés, dont des caméras : $it" }
        CAMERA_WORDS.find(text.lowercase())?.let { weak += "Se présente avec le mot « ${it.value} »" }
        return when {
            strong.isNotEmpty() -> Verdict(Level.CAMERA, strong + weak)
            weak.isNotEmpty() -> Verdict(
                Level.SUSPECT,
                weak + if (d.isGateway) listOf("C'est la box : souvent normal (télévision)") else emptyList()
            )
            d.isGateway -> Verdict(Level.OK, listOf("Box / routeur"))
            d.clues.isEmpty() -> Verdict(Level.UNKNOWN, listOf("Appareil présent mais non identifié"))
            else -> Verdict(Level.OK, listOf("Aucun signe de caméra"))
        }
    }

    private val SSID_CAM = Regex(
        "(?<![a-z])((hd|ip|wifi|wi-fi|web|net|mini|spy|smart)[ _-]?)*cam(era|éra)?s?(?![a-z])"
    )
    private val SSID_IPC = Regex("(?<![a-z])ipc(?![a-z])")

    /** Juge un réseau Wi-Fi visible d'après son nom et le fabricant de son émetteur. */
    fun judgeWifi(ssid: String, vendor: String?): Verdict {
        val name = ssid.lowercase()
        val reasons = mutableListOf<String>()
        if (SSID_IPC.containsMatchIn(name)) reasons += "Nom contenant « IPC » (IP Camera)"
        if (SSID_CAM.containsMatchIn(name)) reasons += "Nom contenant « cam »"
        cameraBrand(name)?.let { reasons += "Marque de caméra dans le nom : $it" }
        mixedBrand(name)?.let { reasons += "Objet connecté dans le nom : $it" }
        if (vendor != null) reasons += "Émetteur fabriqué par $vendor"
        return if (reasons.isEmpty()) Verdict(Level.OK, emptyList()) else Verdict(Level.SUSPECT, reasons)
    }

    fun distance(dbm: Int) = when {
        dbm >= -50 -> "signal très fort : tout près"
        dbm >= -65 -> "signal fort : même logement probable"
        dbm >= -78 -> "signal moyen"
        else -> "signal faible : probablement chez un voisin"
    }
}

/** Fabricants de caméras reconnus par le début de l'adresse MAC. */
object Oui {
    private val table: Map<String, String> by lazy {
        Oui::class.java.getResourceAsStream("/oui-cameras.txt")!!.bufferedReader().readLines()
            .filter { it.contains('\t') }.associate { it.substringBefore('\t') to it.substringAfter('\t') }
    }
    fun vendor(mac: String?): String? {
        val hex = mac?.replace(":", "")?.uppercase()?.takeIf { it.length == 12 } ?: return null
        val first = hex.substring(0, 2).toIntOrNull(16) ?: return null
        // Un point d'accès secondaire met souvent à 1 le bit « adresse locale ».
        return table[hex.substring(0, 6)] ?: table["%02X".format(first and 0xFD) + hex.substring(2, 6)]
    }
}
