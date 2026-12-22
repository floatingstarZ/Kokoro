package io.kokoro.mobile

import android.Manifest
import android.app.Activity
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.util.Log
import android.view.Gravity
import android.view.ViewGroup.LayoutParams
import android.view.View
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.TextView
import android.webkit.WebView

/** Only instantiated by a debuggable APK. Never accept packet contents or exception text. */
internal fun Activity.connectionDebug(): ConnectionDebug = DebugPanel(this)

private class DebugPanel(private val activity: Activity) : ConnectionDebug {
    private var enabled = false
    private var bar: TextView? = null
    private var bridge: NativeBridge? = null

    override fun toggle() = CheckBox(activity).apply {
        text = "调试模式 · 仅本次运行"
        isChecked = enabled
        setOnCheckedChangeListener { _, checked ->
            enabled = checked
            update()
        }
    }

    override fun attach(web: WebView, native: NativeBridge) = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        bridge = native
        bar = TextView(activity).apply {
            textSize = 12f
            gravity = Gravity.CENTER
            setTextColor(0xff97e8d3.toInt())
            setBackgroundColor(0xff163332.toInt())
            val pad = (5 * resources.displayMetrics.density).toInt()
            setPadding(pad, pad, pad, pad)
        }
        addView(bar)
        addView(web, LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT)
        update()
    }

    override fun detach() {
        bridge?.trace = null
        bridge = null
        bar = null
    }

    private fun update() {
        val current = bridge ?: return
        bar?.visibility = if (enabled) View.VISIBLE else View.GONE
        bar?.text = "调试 · 等待下一次请求"
        current.trace = if (!enabled) null else { stage, ms, retries ->
            activity.runOnUiThread {
                if (enabled && bridge === current) {
                    val latency = if (ms > 0) " · $ms ms" else ""
                    val line = "调试 · ${network()} · ${stage.label}$latency · 重连 $retries"
                    bar?.text = line
                    Log.d("KoKoRoLink", line)
                }
            }
        }
    }

    private fun network(): String {
        if (activity.checkSelfPermission(Manifest.permission.ACCESS_NETWORK_STATE) !=
            PackageManager.PERMISSION_GRANTED) return "未知"
        val cm = activity.getSystemService(ConnectivityManager::class.java)
        val caps = cm.getNetworkCapabilities(cm.activeNetwork) ?: return "离线"
        return when {
            caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN) -> "VPN"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "Wi-Fi"
            caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "蜂窝"
            else -> "其他"
        }
    }
}
