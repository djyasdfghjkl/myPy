# 情头聚合站 HarmonyOS

这是一个独立运行的 HarmonyOS ArkTS 版本骨架，目标和 Android 版一致：

- 直接在设备端抓取你给的情头网站
- 支持搜索、来源筛选、分类筛选、收藏、自定义分类
- 支持详情页批量选择图片
- 支持分页，避免一次加载过多导致卡死

## 目录

- `AppScope/`：应用级配置
- `entry/`：主模块
- `entry/src/main/ets/pages/Index.ets`：主页面
- `entry/src/main/ets/common/QingTouService.ets`：动态抓取与状态管理
- `entry/src/main/ets/model/Models.ets`：数据模型

## 说明

当前实现走的是 ArkTS 原生页面，不依赖电脑端 Python 服务，也不依赖外部黑窗口。

由于当前环境无法直接运行 DevEco Studio 做真机编译验证，这一版我已经把鸿蒙工程骨架和核心业务代码落下来了，后续你可以直接在 DevEco Studio 里导入 `qingtou_harmony` 继续调试。
