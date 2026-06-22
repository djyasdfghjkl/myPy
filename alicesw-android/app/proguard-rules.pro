# 保留 JavaScript 接口方法
-keepclassmembers class com.alicesw.app.MainActivity$JSBridge {
    @android.webkit.JavascriptInterface <methods>;
}
-keep class com.alicesw.app.BookData { *; }
