# 情头聚合站 Android

这是一个独立运行的 Android App，不再依赖电脑端 Python 服务，也不需要启动任何黑窗口。

## 构建

1. 进入 `qingtou_android`
2. 执行 `gradlew.bat assembleDebug`
3. 安装生成的 APK 到安卓手机或模拟器

## 当前架构

- 启动后直接加载本地 `assets/web/index.html`
- 数据由 App 在设备端直接抓取你提供的图片站
- 收藏、分类、最近下载记录保存在本机
- 下载图片会直接保存到系统相册，而不是跳浏览器
