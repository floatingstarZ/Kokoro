package io.kokoro.mobile

import android.view.View
import android.webkit.WebView
import android.widget.CheckBox

internal interface ConnectionDebug {
    fun toggle(): CheckBox
    fun attach(web: WebView, native: NativeBridge): View
    fun detach()
}
