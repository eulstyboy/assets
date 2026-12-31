package fr.eulst.detecteur

import android.Manifest
import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.location.LocationManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import java.net.Inet4Address
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

data class WifiSeen(val ssid: String, val vendor: String?, val dbm: Int)
data class LocalNet(val ip: String, val gateway: String?)

class MainActivity : Activity() {
    private lateinit var button: Button
    private lateinit var bar: ProgressBar
    private lateinit var status: TextView
    private lateinit var results: LinearLayout

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val page = column().apply { setPadding(dp(20), dp(24), dp(20), dp(32)) }
        page.addView(text("Détecteur de caméras", 26f, INK, bold = true))
        page.addView(text("À lancer en arrivant dans un Airbnb ou un hôtel, une fois connecté au Wi-Fi du logement.", 15f, MUTED), gap(6))
        button = Button(this).apply {
            text = "Lancer la vérification"
            isAllCaps = false
            textSize = 17f
            setTextColor(BG)
            background = box(ACCENT, 14)
            minHeight = dp(54)
            setOnClickListener { askThenRun() }
        }
        page.addView(button, gap(18))
        bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply { visibility = View.GONE }
        page.addView(bar, gap(12))
        status = text("", 14f, MUTED)
        page.addView(status, gap(4))
        results = column()
        page.addView(results)
        val scroll = ScrollView(this).apply { setBackgroundColor(BG); isFillViewport = true; addView(page) }
        scroll.setOnApplyWindowInsetsListener { v, insets ->
            @Suppress("DEPRECATION")
            v.setPadding(0, insets.systemWindowInsetTop, 0, insets.systemWindowInsetBottom)
            insets
        }
        setContentView(scroll)
        showLimits()
    }

    private fun askThenRun() {
        if (hasLocation()) run()
        else requestPermissions(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION), 1)
    }

    // Même en cas de refus on lance : seules les étapes 1 à 3 seront faites.
    override fun onRequestPermissionsResult(code: Int, p: Array<out String>, r: IntArray) {
        if (r.isNotEmpty()) run()
    }

    private fun hasLocation() =
        checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED

    private fun run() {
        if (!button.isEnabled) return
        button.isEnabled = false
        button.alpha = .5f
        bar.visibility = View.VISIBLE
        results.removeAllViews()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        Thread {
            var devices: List<Device>? = null
            var wifis: List<WifiSeen>? = null
            var net: LocalNet? = null
            var error: String? = null
            try {
                step("1/4 · Lecture de l'adresse IP…")
                net = bindToWifi()
                net?.let {
                    val scanner = Scanner(it.ip, it.gateway)
                    step("2/4 · Recherche des appareils connectés…")
                    scanner.discover(::progress)
                    step("3/4 · Recherche des ports vidéo…")
                    devices = scanner.scanPorts(::progress)
                }
                step("4/4 · Écoute des Wi-Fi proches…")
                wifis = nearbyWifi()
            } catch (e: Exception) {
                error = e.message ?: e.javaClass.simpleName
            } finally {
                connectivity().bindProcessToNetwork(null)
            }
            runOnUiThread { if (!isDestroyed) show(net, devices, wifis, error) }
        }.start()
    }

    private fun step(label: String) = runOnUiThread { status.text = label; bar.progress = 0 }
    private fun progress(p: Int) = runOnUiThread { bar.progress = p }

    private fun connectivity() = getSystemService(ConnectivityManager::class.java)

    /** Force le trafic par le Wi-Fi : sinon Android peut préférer la 4G ou un VPN. */
    @Suppress("DEPRECATION")
    private fun bindToWifi(): LocalNet? {
        val cm = connectivity()
        val network = cm.allNetworks.firstOrNull {
            val c = cm.getNetworkCapabilities(it)
            c != null && c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) && !c.hasTransport(NetworkCapabilities.TRANSPORT_VPN)
        } ?: return null
        val link = cm.getLinkProperties(network) ?: return null
        val ip = link.linkAddresses.map { it.address }.firstOrNull { it is Inet4Address }?.hostAddress ?: return null
        val gateway = link.routes.firstOrNull { it.isDefaultRoute && it.gateway is Inet4Address }?.gateway?.hostAddress
        cm.bindProcessToNetwork(network)
        return LocalNet(ip, gateway)
    }

    /** Étape 4 : netsh wlan show networks. Null si Android nous l'interdit. */
    @Suppress("DEPRECATION")
    private fun nearbyWifi(): List<WifiSeen>? {
        val location = getSystemService(LocationManager::class.java)
        val on = if (Build.VERSION.SDK_INT >= 28) location.isLocationEnabled
        else location.isProviderEnabled(LocationManager.GPS_PROVIDER) || location.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
        if (!hasLocation() || !on) return null
        val wifi = applicationContext.getSystemService(WifiManager::class.java)
        val done = CountDownLatch(1)
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context?, i: Intent?) = done.countDown()
        }
        registerReceiver(receiver, IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION))
        try {
            // Android limite les scans (4 toutes les 2 min) ; sinon on lit les derniers résultats connus.
            if (wifi.startScan()) done.await(12, TimeUnit.SECONDS)
        } finally {
            unregisterReceiver(receiver)
        }
        return wifi.scanResults.map { WifiSeen(it.SSID.orEmpty(), Oui.vendor(it.BSSID), it.level) }
    }

    internal fun show(net: LocalNet?, devices: List<Device>?, wifis: List<WifiSeen>?, error: String?) {
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        button.isEnabled = true
        button.alpha = 1f
        button.text = "Relancer"
        bar.visibility = View.GONE
        status.text = ""
        results.removeAllViews()

        val judged = devices.orEmpty().map { it to Rules.judge(it) }.sortedBy { it.second.level }
        val seen = wifis.orEmpty().groupBy { it.ssid to it.vendor }.map { it.value.maxBy { w -> w.dbm } }
            .map { it to Rules.judgeWifi(it.ssid, it.vendor) }
            .sortedWith(compareBy({ it.second.level }, { -it.first.dbm }))
        val cameras = judged.count { it.second.level == Level.CAMERA }
        val suspects = judged.count { it.second.level == Level.SUSPECT } + seen.count { it.second.level == Level.SUSPECT }
        val others = judged.count { !it.first.isSelf && !it.first.isGateway }
        val incomplete = net == null || wifis == null || error != null || others == 0

        val (title, color) = when {
            cameras > 0 -> "$cameras caméra${s(cameras)} probable${s(cameras)}" to RED
            suspects > 0 -> "$suspects élément${s(suspects)} à vérifier" to AMBER
            incomplete -> "Vérification incomplète" to AMBER
            else -> "Aucun signe de caméra sur le réseau" to ACCENT
        }
        results.addView(card(title, listOfNotNull(
            error?.let { "Erreur pendant le scan : $it" },
            if (net == null) "Tu n'es pas connecté au Wi-Fi : le réseau du logement n'a pas été scanné." else null,
            if (net != null && error == null && others == 0)
                "Aucun autre appareil visible. Ce Wi-Fi isole peut-être ses clients (fréquent à l'hôtel) : ce scan ne prouve alors rien." else null,
            if (wifis == null) "Wi-Fi proches non listés : autorise la position exacte et active la localisation." else null,
        ), color, 20f), gap(20))

        if (net != null) {
            section("Appareils connectés", "Réseau ${net.ip.substringBeforeLast('.')}.0/24 · ton adresse : ${net.ip}")
            judged.forEach { (d, v) ->
                val lines = v.reasons.toMutableList()
                if (d.openPorts.isNotEmpty()) lines += "Ports ouverts : ${d.openPorts.joinToString()}"
                if (d.clues.isNotEmpty()) lines += d.clues.take(4).joinToString("\n")
                results.addView(card("${d.ip} · ${label(v.level)}", lines, color(v.level)), gap(8))
            }
        }
        if (wifis != null) {
            section("Wi-Fi autour de toi", "${seen.size} réseau${if (seen.size > 1) "x" else ""} visible${s(seen.size)}")
            seen.forEach { (w, v) ->
                val name = w.ssid.ifEmpty { "Réseau masqué" }
                results.addView(card(name, v.reasons + "${w.dbm} dBm, ${Rules.distance(w.dbm)}", color(v.level)), gap(8))
            }
        }
        showLimits()
    }

    private fun showLimits() {
        section("À savoir", null)
        results.addView(card("Un résultat vide ne garantit rien", listOf(
            "Une caméra qui enregistre sur carte SD, passe par la 4G, est éteinte ou se trouve sur un autre Wi-Fi reste invisible ici.",
            "Regarde aussi les détecteurs de fumée, réveils, chargeurs et prises face au lit ou à la douche.",
            "Ne scanne que les réseaux où tu es invité.",
        ), MUTED), gap(8))
    }

    private fun s(n: Int) = if (n > 1) "s" else ""
    private fun label(l: Level) = when (l) {
        Level.CAMERA -> "caméra probable"
        Level.SUSPECT -> "à vérifier"
        Level.UNKNOWN -> "non identifié"
        Level.OK -> "rien de suspect"
    }
    private fun color(l: Level) = when (l) {
        Level.CAMERA -> RED
        Level.SUSPECT -> AMBER
        Level.UNKNOWN -> MUTED
        Level.OK -> ACCENT
    }

    private fun section(title: String, sub: String?) {
        results.addView(text(title, 19f, INK, bold = true), gap(26))
        if (sub != null) results.addView(text(sub, 14f, MUTED), gap(2))
    }

    private fun card(title: String, lines: List<String>, color: Int, size: Float = 16f) = column().apply {
        background = box(SURFACE, 14)
        setPadding(dp(16), dp(14), dp(16), dp(14))
        addView(text(title, size, if (color == MUTED) INK else color, bold = true))
        lines.forEach { addView(text(it, 14f, SOFT), gap(5)) }
    }

    private fun column() = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
    private fun text(t: String, size: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = t
        textSize = size
        setTextColor(color)
        if (bold) typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
    }
    private fun box(color: Int, radius: Int) = GradientDrawable().apply { setColor(color); cornerRadius = dp(radius).toFloat() }
    private fun gap(top: Int) = LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(top) }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    private companion object {
        val BG = Color.parseColor("#0E1514")
        val SURFACE = Color.parseColor("#1A2422")
        val INK = Color.parseColor("#F1F6F4")
        val SOFT = Color.parseColor("#C5D1CD")
        val MUTED = Color.parseColor("#93A29E")
        val ACCENT = Color.parseColor("#7DD3C0")
        val AMBER = Color.parseColor("#F2BE5C")
        val RED = Color.parseColor("#FF8A7A")
    }
}
