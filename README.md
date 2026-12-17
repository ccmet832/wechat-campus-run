# 微信小程序校园跑自动化示例

一个 Windows 电脑微信小程序自动化示例：通过 WMPFDebugger 连接小程序运行时，替换定位接口、按给定路线驱动跑步，并自动开始和结束。

仓库只包含通用化后的自动化代码、示例配置和合成的示例路线，不包含任何人的账号、Cookie、token、照片、真实学校名称、真实坐标或真实运动路线。

## 工作原理

- [WMPFDebugger](https://github.com/evi0s/WMPFDebugger) 使用 Frida 注入微信小程序运行时，并提供本地 Chrome DevTools Protocol 代理。
- 脚本 `sport_auto.py` 连接该代理，在小程序上下文中替换 `wx.getLocation`、`wx.onLocationChange`、`wx.startLocationUpdateBackground` 等接口。
- 脚本通过 `--dry-run` 之外的模式触发“开始”，驱动路线点，达到目标里程后触发“结束”，最后查询服务器记录核对完成状态。
- 开始和结束照片仍由用户在电脑微信弹出的文件选择框里手动选择；该接口在电脑微信上不会调用摄像头。

这个实现是按某一类校园跑小程序的数据结构和流程编写的；换成其他小程序时，需要按实际情况修改配置、页面路径、字段和接口。

## 环境要求

- Windows 10/11 x64
- 64 位 Python 3.10+
- 电脑微信 4.x（WMPFDebugger 需要能识别当前的 WMPF 运行时）
- 你自己的微信账号和目标小程序登录态
- 从 WMPFDebugger 上游项目下载的 Windows 可执行文件

## 安装

1. 运行 `setup.cmd`，创建 `.venv` 并安装 `requirements.txt` 中的依赖。
2. 从 <https://github.com/evi0s/WMPFDebugger/releases> 下载 Windows x64 版本，把 `wmpfdebugger.exe` 放到：

   ```text
   wmpfdebugger\wmpfdebugger.exe
   ```

3. 复制 `examples\route.example.json` 为 `track_route.json`（或保留示例路径），替换成你自己根据活动范围生成的路线文件。
4. 编辑 `config.json`，填写你自己的配置：

   ```json
   {
     "appid": "YOUR_MINI_PROGRAM_APPID",
     "base_url": "https://YOUR_SERVER.example",
     "weixin_exe": "",
     "miniapp_name": "目标小程序",
     "miniapp_window_title": "",
     "route_file": "track_route.json",
     "debugger_dir": "wmpfdebugger",
     "cdp_port": 62000
   }
   ```

   - `weixin_exe` 留空时脚本会检查常见的 `Tencent\Weixin`、`Tencent\WeChat` 安装位置。也可以填完整路径。
   - `miniapp_name` 用于控制台提示。
   - `miniapp_window_title` 可选，用于检测小程序窗口。
   - `base_url` 只用于脚本末尾查询自己的运动规则和记录，不会提交到仓库。

5. 保证系统时区和当前时间符合目标小程序的开放时段。对中国校园类小程序，通常需要 Windows 时区设置为中国标准时间，并处于活动允许的时段。

## 使用

1. 登录电脑微信并打开目标小程序。
2. 双击 `run_sport.cmd`，或运行：

   ```text
   .venv\Scripts\python.exe sport_auto.py
   ```

3. 如果弹出 Windows 管理员确认或防火墙提示，点“是 / 允许”。
4. 小程序连上调试桥后，脚本会切换到运动页、注入路线并触发“开始”。
5. 在文件选择框中选择一张本人正面照片。
6. 保持脚本窗口、微信和小程序窗口开着，等待达标。
7. 达标后脚本会触发“结束”，此时再选择一张结束照片。
8. 等脚本显示运动记录和学期次数核对结果。

只验证连接、页面切换、路线注入和范围判断，不开始运动：

```text
.venv\Scripts\python.exe sport_auto.py --dry-run
```

## 路线文件格式

`track_route.json` 至少包含：

- `interval_ms`：两次定位事件的间隔，默认 1600ms。
- `speed_mps`：模拟速度。
- `points`：`[{ "lat": ..., "lng": ... }]` 数组，使用小程序 `wx.getLocation({type:"gcj02"})` 的坐标体系。
- 可选：`name`、`source`、`lap_length_m`、`step_m`、`target_m`。

仓库中的 `examples/route.example.json` 使用 `(0, 0)` 附近的人造椭圆，仅用于展示格式，不代表任何真实地点。

## 文件

- `sport_auto.py`：自动连接、注入、开始、监控、结束和服务器核对。
- `config.json`：本地配置，仓库里的 appid/base_url 为空。
- `run_sport.cmd`：调用本地 `.venv` 运行脚本。
- `setup.cmd`：创建 `.venv` 并安装依赖。
- `debugger_launcher.ps1`：以管理员权限启动外部 WMPFDebugger。
- `examples/route.example.json`：合成示例路线。
- `NOTICE.md`：第三方组件说明。

## 说明

- 仓库不包含 WMPFDebugger，需要从上游项目自行下载。
- WMPFDebugger 需要匹配微信的 WMPF 运行时版本；微信大版本升级后可能需要更新 WMPFDebugger。
- 不同小程序的接口路径、页面路径、字段名和规则校验方式可能不同；请按自己的目标修改。
- 仓库中不包含任何真实账号凭据或个人数据；运行时使用的登录态来自本机微信。
