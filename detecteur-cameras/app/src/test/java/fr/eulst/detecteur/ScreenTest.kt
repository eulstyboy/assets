package fr.eulst.detecteur

import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import android.view.ViewGroup
import java.io.File
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Ouvre l'écran et l'enregistre dans build/ecrans pour contrôle visuel. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w390dp-h844dp-xhdpi")
class ScreenTest {
    private fun shot(a: MainActivity, name: String) {
        val v = (a.findViewById<ViewGroup>(android.R.id.content).getChildAt(0) as ViewGroup).getChildAt(0)
        v.measure(View.MeasureSpec.makeMeasureSpec(780, View.MeasureSpec.EXACTLY), 0)
        v.layout(0, 0, 780, v.measuredHeight)
        val b = Bitmap.createBitmap(780, v.measuredHeight, Bitmap.Config.ARGB_8888)
        Canvas(b).apply { drawColor(0xFF0E1514.toInt()); v.draw(this) }
        File("build/ecrans").mkdirs()
        File("build/ecrans/$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test fun ecrans() {
        val a = Robolectric.buildActivity(MainActivity::class.java).setup().get()
        shot(a, "accueil")
        a.show(
            LocalNet("192.168.1.26", "192.168.1.254"),
            listOf(
                Device("192.168.1.26").apply { isSelf = true },
                Device("192.168.1.41").apply { rtsp = true; onvif = true; openPorts += listOf(80, 554); clues += "Hikvision DS-2CD" },
                Device("192.168.1.57"),
                Device("192.168.1.254").apply { isGateway = true; openPorts += 80; clues += "nginx" },
            ),
            listOf(WifiSeen("Livebox-1A2B", null, -61), WifiSeen("HD WiFi Cam", null, -44)), null
        )
        shot(a, "resultats")
        a.show(null, null, null, null)
        shot(a, "sans-wifi")
    }
}
