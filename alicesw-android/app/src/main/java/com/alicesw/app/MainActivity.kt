package com.alicesw.app

import android.annotation.SuppressLint
import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.DocumentsContract
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import com.google.gson.Gson
import java.io.File

/**
 * 主界面 - WebView + JavaScript 桥接
 */
class MainActivity : AppCompatActivity() {

    private lateinit var webView: WebView
    private val gson = Gson()

    private val rootDir: File
        get() = File(Environment.getExternalStorageDirectory(), "alisi_txt")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        webView = WebView(this)
        setContentView(webView)

        requestStoragePermission()

        setupWebView()
        webView.loadUrl("file:///android_asset/index.html")
    }

    private fun requestStoragePermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            try {
                val intent = Intent(android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION)
                intent.data = Uri.parse("package:$packageName")
                startActivity(intent)
            } catch (e: Exception) {
                e.printStackTrace()
            }
        } else {
            ActivityCompat.requestPermissions(
                this,
                arrayOf(Manifest.permission.WRITE_EXTERNAL_STORAGE),
                100
            )
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun setupWebView() {
        webView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = true
            allowContentAccess = true
            useWideViewPort = true
            builtInZoomControls = false
        }
        webView.webChromeClient = WebChromeClient()
        webView.addJavascriptInterface(JSBridge(), "AndroidBridge")
    }

    /** JavaScript 桥接 - HTML 页面通过 AndroidBridge.xxx() 调用 */
    inner class JSBridge {
        @JavascriptInterface
        fun search(keyword: String, page: Int): String {
            val result = ScraperEngine.search(keyword, page)
            return gson.toJson(result)
        }

        @JavascriptInterface
        fun getChapters(bookId: String): String {
            val result = ScraperEngine.getChapters(bookId)
            return gson.toJson(result)
        }

        @JavascriptInterface
        fun downloadChapter(url: String): String {
            val html = ScraperEngine.fetchUrl(url) ?: return ""
            return ScraperEngine.extractContent(html)
        }

        @JavascriptInterface
        fun saveFile(dirName: String, fileName: String, content: String) {
            try {
                val bookDir = File(rootDir, dirName)
                bookDir.mkdirs()
                val file = File(bookDir, fileName)
                file.writeText(content, Charsets.UTF_8)
            } catch (e: Exception) {
                e.printStackTrace()
            }
        }

        @JavascriptInterface
        fun getSavePath(): String {
            return rootDir.absolutePath
        }

        @JavascriptInterface
        fun getBookPath(dirName: String): String {
            return File(rootDir, dirName).absolutePath
        }

        @JavascriptInterface
        fun openFolder(dirName: String) {
            try {
                val folder = File(rootDir, dirName)
                if (!folder.exists()) {
                    folder.mkdirs()
                }
                val path = folder.absolutePath
                val intent = Intent(Intent.ACTION_VIEW)
                val uri = DocumentsContract.buildDocumentUri(
                    "com.android.externalstorage.documents",
                    "primary:${path.replace("/storage/emulated/0/", "")}"
                )
                intent.setDataAndType(uri, DocumentsContract.Document.MIME_TYPE_DIR)
                intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                startActivity(intent)
            } catch (e: Exception) {
                e.printStackTrace()
                try {
                    val intent = Intent(Intent.ACTION_VIEW)
                    val folder = File(rootDir, dirName)
                    intent.setDataAndType(Uri.fromFile(folder), "resource/folder")
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    startActivity(intent)
                } catch (e2: Exception) {
                    e2.printStackTrace()
                }
            }
        }

        @JavascriptInterface
        fun copyText(text: String) {
            try {
                val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                val clip = ClipData.newPlainText("路径", text)
                clipboard.setPrimaryClip(clip)
            } catch (e: Exception) {
                e.printStackTrace()
            }
        }
    }
}
