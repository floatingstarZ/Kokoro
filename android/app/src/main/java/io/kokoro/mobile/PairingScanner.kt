package io.kokoro.mobile

import android.content.Context
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import com.google.zxing.BarcodeFormat
import com.journeyapps.barcodescanner.CameraPreview
import com.journeyapps.barcodescanner.DecoratedBarcodeView
import com.journeyapps.barcodescanner.DefaultDecoderFactory

// Decode in the existing window. No scan Intent, saved image or activity result
// containing the one-time credentials.
internal class PairingScanner(context: Context) : LinearLayout(context) {
    private val preview = DecoratedBarcodeView(context)
    private val cancel = Button(context, null, android.R.attr.borderlessButtonStyle)

    init {
        orientation = VERTICAL
        addView(TextView(context).apply {
            text = "将电脑「手机管理」中的二维码对准取景框"
            textSize = 16f
            setTextColor(0xfff1efff.toInt())
            gravity = Gravity.CENTER
            val padding = (16 * resources.displayMetrics.density).toInt()
            setPadding(padding, padding, padding, padding)
        })
        preview.statusView.visibility = GONE
        preview.decoderFactory = DefaultDecoderFactory(listOf(BarcodeFormat.QR_CODE))
        addView(preview, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        cancel.text = "取消扫码"
        cancel.textSize = 16f
        cancel.setTextColor(0xffb4a5ff.toInt())
        addView(cancel, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
    }

    fun start(done: (PairingCode?, String?) -> Unit) {
        cancel.setOnClickListener { done(null, null) }
        preview.barcodeView.addStateListener(object : CameraPreview.StateListener {
            override fun previewSized() {}
            override fun previewStarted() {}
            override fun previewStopped() {}
            override fun cameraClosed() {}
            override fun cameraError(error: Exception) {
                done(null, "相机无法打开，请检查相机权限或使用账号登录")
            }
        })
        preview.decodeSingle { result ->
            val code = PairingCode.parse(result.text)
            if (code == null) done(null, "二维码无效，请扫描电脑「手机管理」中的配对码")
            else done(code, null)
        }
        preview.resume()
    }

    fun stop() {
        preview.barcodeView.stopDecoding()
        preview.pause()
    }
}
