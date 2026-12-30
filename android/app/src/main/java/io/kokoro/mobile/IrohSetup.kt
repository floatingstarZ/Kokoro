package io.kokoro.mobile

import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import org.json.JSONObject
import java.security.MessageDigest

/** The manifest restricts this explicit broadcast to the system and authorized ADB shell. */
class IrohSetup : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != "io.kokoro.mobile.IROH_SETUP") return
        val endpoint = intent.getStringExtra("endpoint") ?: return
        val hint = intent.getStringExtra("hint") ?: return
        if (!irohEndpoint.matches(endpoint) || !irohRelay.matches(hint)) return
        val binding = intent.getStringExtra("ssh_binding")
        if (binding != null && !binding.matches(Regex("[a-f0-9]{64}"))) return
        if (saveTarget(context, endpoint, hint, binding)) {
            resultCode = Activity.RESULT_OK
        }
    }

    companion object {
        private fun settings(context: Context) = context.getSharedPreferences("iroh", Context.MODE_PRIVATE)
        fun saveTarget(context: Context, endpoint: String, hint: String, sshBinding: String? = null) =
            settings(context).edit().putString("endpoint", endpoint).putString("hint", hint)
                .putString("ssh_binding", sshBinding).commit()

        fun target(context: Context): Pair<String, String>? {
            val prefs = settings(context)
            val endpoint = prefs.getString("endpoint", null) ?: return null
            return endpoint to (prefs.getString("hint", null) ?: return null)
        }
        // A USB upgrade changes only the route, and only for the matching saved pair.
        fun route(context: Context, saved: JSONObject): JSONObject {
            if (!saved.getString("endpoint").startsWith("ssh://")) return saved
            val binding = settings(context).getString("ssh_binding", null) ?: return saved
            val digest = MessageDigest.getInstance("SHA-256").digest(saved.getString("channel").toByteArray())
            if (binding != digest.joinToString("") { "%02x".format(it) }) return saved
            val (endpoint, hint) = target(context) ?: return saved
            return JSONObject().put("endpoint", endpoint).put("irohRelay", hint)
                .put("device", saved.getString("device")).put("channel", saved.getString("channel"))
                .put("keys", saved.getJSONArray("keys"))
        }

        fun clear(context: Context) = settings(context).edit().clear().apply()
    }
}
