#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""微信小程序校园跑自动化示例

功能：检查/启动 WMPFDebugger，连接目标小程序，注入操场跑道定位，
触发开始，驱动目标里程，达标后触发结束并核对服务器记录。
开始和结束照片需要在 PC 微信弹出的文件选择框里手动选择。
"""

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import time
import winsound
from pathlib import Path

import websocket

BASE = Path(__file__).resolve().parent


def load_config():
    path = BASE / "config.json"
    if not path.exists():
        path = BASE / "config.example.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


CONFIG = load_config()
APPID = str(CONFIG.get("appid", ""))
CDP_PORT = int(CONFIG.get("cdp_port", 62000))
WS_URL = f"ws://127.0.0.1:{CDP_PORT}/{APPID}"
BASE_URL = str(CONFIG.get("base_url", "")).rstrip("/")
DISPLAY_NAME = str(CONFIG.get("miniapp_name", "目标小程序"))
MINIAPP_WINDOW_TITLE = str(CONFIG.get("miniapp_window_title", ""))
ROUTE_FILE = BASE / str(CONFIG.get("route_file", "examples/route.example.json"))
debugger_dir = BASE / str(CONFIG.get("debugger_dir", "wmpfdebugger"))
DEBUGGER_EXE = debugger_dir / "wmpfdebugger.exe"
DEBUGGER_LAUNCHER = BASE / "debugger_launcher.ps1"
DEBUGGER_LOG = debugger_dir / "wmpf_elevated.log"
SPORT_ROUTE = "pages/tabbar/student/sport/index"
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def find_weixin_exe():
    configured = str(CONFIG.get("weixin_exe", "")).strip()
    candidates = []
    if configured:
        candidates.append(Path(configured))
    for env_name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        root = os.environ.get(env_name)
        if root:
            base = Path(root) / "Tencent"
            candidates.extend([
                base / "Weixin" / "Weixin.exe",
                base / "WeChat" / "WeChat.exe",
                base / "WeChat" / "Weixin.exe",
            ])
    for path in candidates:
        if path.exists():
            return path
    return None


WEIXIN_EXE = find_weixin_exe()


def out(message=""):
    print(message, flush=True)


def beep():
    try:
        winsound.Beep(1000, 350)
    except Exception:
        pass


def keep_awake(on=True):
    try:
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def weixin_running():
    try:
        user32 = ctypes.windll.user32
        titles = ["微信"]
        if MINIAPP_WINDOW_TITLE:
            titles.append(MINIAPP_WINDOW_TITLE)
        for title in titles:
            if user32.FindWindowW(None, title):
                return True
    except Exception:
        pass
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Weixin.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            timeout=5,
        )
        text = (result.stdout or b"").decode("mbcs", errors="ignore")
        return "Weixin.exe" in text
    except Exception:
        return False


def tcp_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.7):
            return True
    except OSError:
        return False


def debugger_running():
    return tcp_open(CDP_PORT)


def ensure_weixin_running():
    if weixin_running():
        return True
    if not WEIXIN_EXE or not WEIXIN_EXE.exists():
        out("没有找到电脑微信。请在 config.json 的 weixin_exe 中填写 Weixin.exe 的完整路径。")
        return False
    out("电脑微信尚未运行，正在启动...")
    try:
        subprocess.Popen([str(WEIXIN_EXE)])
    except Exception as exc:
        out(f"启动电脑微信失败：{exc}")
        return False
    for _ in range(20):
        if weixin_running():
            time.sleep(3)
            return True
        time.sleep(1)
    out("电脑微信没有成功启动。")
    return False


def ensure_debugger():
    if debugger_running():
        out("调试桥已运行。")
        return True
    if not DEBUGGER_EXE.exists() or not DEBUGGER_LAUNCHER.exists():
        out("找不到 WMPFDebugger。请按 README 下载，把 wmpfdebugger.exe 放到 wmpfdebugger 文件夹。")
        return False
    out("调试桥没有运行，正在请求管理员权限启动。")
    out("如果弹出 Windows 管理员确认 / 防火墙提示，请点“是/允许”。")
    cmd = (
        "Start-Process powershell.exe -Verb RunAs -WindowStyle Hidden "
        "-ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',"
        f"'{DEBUGGER_LAUNCHER}'"
    )
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd]
        )
    except Exception as exc:
        out(f"请求管理员权限失败：{exc}")
        return False
    for _ in range(30):
        if debugger_running():
            time.sleep(1)
            out("调试桥已启动。")
            return True
        time.sleep(1)
    out("调试桥启动超时。可能没有同意管理员确认，或没有点防火墙“允许”。")
    if DEBUGGER_LOG.exists():
        try:
            tail = DEBUGGER_LOG.read_text(encoding="utf-8", errors="ignore").splitlines()[-8:]
            if tail:
                out("最近调试桥日志：")
                for line in tail:
                    out("  " + line)
        except Exception:
            pass
    return False


class CDP:
    def __init__(self, url, timeout=5):
        self.ws = websocket.create_connection(url, timeout=timeout, enable_multithread=True)
        self.seq = 0

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass

    def _send(self, method, params=None):
        self.seq += 1
        msg = {"id": self.seq, "method": method}
        if params:
            msg["params"] = params
        self.ws.send(json.dumps(msg))
        return self.seq

    def call(self, method, params=None, timeout=10, collect_events=0.0):
        my_id = self._send(method, params)
        events = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            self.ws.settimeout(remaining)
            try:
                raw = self.ws.recv()
            except Exception:
                break
            try:
                obj = json.loads(raw)
            except Exception:
                continue
            if obj.get("id") == my_id:
                if collect_events > 0:
                    end = time.monotonic() + collect_events
                    while time.monotonic() < end:
                        self.ws.settimeout(max(0.1, end - time.monotonic()))
                        try:
                            raw2 = self.ws.recv()
                        except Exception:
                            break
                        try:
                            obj2 = json.loads(raw2)
                        except Exception:
                            continue
                        events.append(obj2)
                return obj, events
            events.append(obj)
        raise TimeoutError(f"CDP {method} 超时")

    def eval(self, expression, context_id=None, await_promise=True, timeout=10):
        params = {
            "expression": expression,
            "returnByValue": True,
            "awaitPromise": await_promise,
        }
        if context_id is not None:
            params["contextId"] = context_id
        response, _ = self.call("Runtime.evaluate", params, timeout=timeout)
        if "error" in response:
            raise RuntimeError(response["error"].get("message", str(response["error"])))
        result = response.get("result", {})
        if "exceptionDetails" in result:
            desc = result["exceptionDetails"].get("exception", {}).get("description")
            if not desc:
                desc = json.dumps(result["exceptionDetails"], ensure_ascii=False)
            raise RuntimeError(desc)
        return result.get("result", {}).get("value")

    def find_app_context(self):
        try:
            _, events = self.call("Runtime.enable", timeout=6, collect_events=0.8)
        except Exception:
            events = []
        candidates = []
        for event in events:
            if event.get("method") == "Runtime.executionContextCreated":
                ctx = event.get("params", {}).get("context", {})
                cid = ctx.get("id")
                if cid is not None:
                    candidates.append(cid)
        for cid in range(1, 13):
            if cid not in candidates:
                candidates.append(cid)
        for cid in candidates:
            try:
                value = self.eval(
                    "typeof wx==='object' && typeof getCurrentPages==='function' && typeof App==='function'",
                    context_id=cid,
                    timeout=1.5,
                )
                if value:
                    return cid
            except Exception:
                continue
        return None


def parse_json_value(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return {"error": value}
    return value


def read_page(cdp, ctx):
    expression = r"""
(function(){
  try {
    var ps = getCurrentPages() || [];
    var p = ps[ps.length - 1];
    var d = (p && p.data) || {};
    var r = d.sportRules || {};
    var info = d.sportInfo || {};
    var vm = p && p.$vm;
    var refs = vm && vm.$refs;
    return JSON.stringify({
      route: p && p.route,
      routeList: ps.map(function(x){ return x.route; }),
      status: d.sportStatus || '',
      sportType: d.sportType,
      over: !!d.sportIsOver,
      dist: Number(d.sportDistance || 0),
      time: Number(d.sportTime || 0),
      rulesLoaded: !!d.sportRules,
      rulesType: r.type,
      milage: Number(r.milage || 0),
      timeRule: r.timeRule || '',
      limitTime: r.limitTime || '',
      sid: info.id || null,
      finish: info.finishTime || null,
      hasVm: !!vm,
      hasMapRef: !!(refs && refs.map),
      spoof: !!globalThis.__sportSpoof
    });
  } catch (e) {
    return JSON.stringify({error: String(e)});
  }
})()
"""
    return parse_json_value(cdp.eval(expression, context_id=ctx, await_promise=True))


def wait_for_miniapp():
    out(f"等待“{DISPLAY_NAME}”小程序连接调试桥...")
    out(f"请在电脑微信中打开{DISPLAY_NAME}；如果它已经开着但连不上，请关闭后重新打开一次。")
    last_notice = 0.0
    while True:
        try:
            cdp = CDP(WS_URL, timeout=4)
            try:
                ctx = cdp.find_app_context()
            except Exception:
                ctx = None
            if ctx is not None:
                state = read_page(cdp, ctx)
                if state and state.get("route"):
                    out("小程序已连接。")
                    return cdp, ctx
            cdp.close()
        except Exception:
            pass
        now = time.monotonic()
        if now - last_notice >= 20:
            out("仍在等待小程序连接...")
            last_notice = now
        time.sleep(2)


def switch_to_sport(cdp, ctx):
    state = read_page(cdp, ctx)
    if state is None:
        return None
    if state.get("route") == SPORT_ROUTE:
        return state
    out(f"当前页面是 {state.get('route')}，正在切换到运动页面...")
    try:
        cdp.eval(
            "wx.switchTab({url:'/%s'})" % SPORT_ROUTE,
            context_id=ctx,
            await_promise=False,
        )
    except Exception as exc:
        out(f"切换页面失败：{exc}")
        return None
    for _ in range(20):
        time.sleep(0.5)
        state = read_page(cdp, ctx)
        if state and state.get("route") == SPORT_ROUTE:
            return state
    state = read_page(cdp, ctx)
    if state:
        out(f"当前页面：{state.get('route')}。请在微信里进入{DISPLAY_NAME}的运动首页。")
    return None


def window_time_ok(limit_time):
    if not limit_time:
        return True
    try:
        intervals = json.loads(limit_time) if isinstance(limit_time, str) else limit_time
    except Exception:
        return True
    if not isinstance(intervals, list):
        return True
    now = time.strftime("%H:%M")
    for item in intervals:
        start = str(item.get("startTime", ""))[:5]
        end = str(item.get("endTime", ""))[:5]
        if start and end and start <= now <= end:
            return True
    return False


def build_spoof_js(route):
    points = [{"lat": p["lat"], "lng": p["lng"]} for p in route["points"]]
    payload = {
        "points": points,
        "stepM": route["step_m"],
        "speed": route["speed_mps"],
        "intervalMs": route["interval_ms"],
        "lapM": route.get("lap_length_m", 0),
        "targetM": route.get("target_m", 4600),
    }
    route_json = json.dumps(payload, separators=(",", ":"))
    return r"""
(function(){
  if (globalThis.__sportSpoof && typeof globalThis.__sportSpoof.restore === 'function') {
    try { globalThis.__sportSpoof.restore(); } catch(e) {}
  }
  var R = ROUTE_PAYLOAD;
  var st = {
    installed: true,
    points: R.points,
    stepM: R.stepM,
    speed: R.speed,
    intervalMs: R.intervalMs,
    idx: 0,
    tickCount: 0,
    callbacks: new Set(),
    running: false,
    current: R.points[0],
    orig: {},
    patchResults: {},
    restore: function(){
      this.running = false;
      this.callbacks.clear();
      for (var k in this.orig) {
        if (this.orig[k]) { try { wx[k] = this.orig[k]; } catch (e) {} }
      }
      if (globalThis.__sportSpoof === this) globalThis.__sportSpoof = null;
      return 'restored';
    },
    emitNext: function(){
      if (this.idx >= this.points.length) return null;
      var p = this.points[this.idx++];
      this.tickCount++;
      this.current = p;
      var ev = {latitude:p.lat, longitude:p.lng, speed:this.speed, accuracy:5, altitude:520, verticalAccuracy:5, horizontalAccuracy:5};
      var cbs = Array.from(this.callbacks);
      for (var i = 0; i < cbs.length; i++) { try { cbs[i](ev); } catch (e) {} }
      return {idx:this.idx, lat:p.lat, lng:p.lng, callbacks:cbs.length};
    }
  };
  function patch(name, fn) {
    st.orig[name] = wx[name];
    var ok = false;
    try { wx[name] = fn; ok = (wx[name] === fn); } catch (e) {}
    if (!ok) {
      try { Object.defineProperty(wx, name, {value: fn, configurable: true, writable: true, enumerable: true}); ok = (wx[name] === fn); } catch (e) {}
    }
    st.patchResults[name] = ok;
    return ok;
  }
  function makeEvent(moving) {
    return {latitude: st.current.lat, longitude: st.current.lng, speed: moving ? st.speed : 0,
            accuracy: 5, altitude: 520, verticalAccuracy: 5, horizontalAccuracy: 5};
  }
  patch('getLocation', function(opts) {
    var o = opts || {};
    var ev = makeEvent(st.running);
    setTimeout(function(){ try { o.success && o.success(ev); o.complete && o.complete(ev); } catch(e) { o.fail && o.fail(e); } }, 0);
  });
  patch('getSetting', function(opts) {
    var o = opts || {};
    var res = {authSetting:{'scope.userLocation':true,'scope.userLocationBackground':true,'scope.address':true,
      'scope.invoice':true,'scope.invoiceTitle':true,'scope.userInfo':true},
      subscriptionsSetting:{mainSwitch:false}, miniprogramAuthSetting:{}};
    setTimeout(function(){ try { o.success && o.success(res); o.complete && o.complete(res); } catch(e) { o.fail && o.fail(e); } }, 0);
  });
  patch('authorize', function(opts) {
    var o = opts || {};
    setTimeout(function(){ try { o.success && o.success({}); o.complete && o.complete({}); } catch(e) { o.fail && o.fail(e); } }, 0);
  });
  function startFake(opts) {
    var o = opts || {};
    st.running = true;
    try { o.success && o.success({}); o.complete && o.complete({}); } catch(e) { o.fail && o.fail(e); }
  }
  patch('startLocationUpdateBackground', startFake);
  patch('startLocationUpdate', startFake);
  patch('onLocationChange', function(cb){
    if (typeof cb === 'function') st.callbacks.add(cb);
  });
  patch('offLocationChange', function(cb){
    if (typeof cb === 'function') st.callbacks.delete(cb);
  });
  patch('stopLocationUpdate', function(opts){
    var o = opts || {};
    st.running = false;
    setTimeout(function(){ try { o.success && o.success({}); o.complete && o.complete({}); } catch(e) { o.fail && o.fail(e); } }, 0);
  });
  globalThis.__sportSpoof = st;
  return JSON.stringify({ok:true, points:st.points.length, patchResults:st.patchResults});
})()
""".replace("ROUTE_PAYLOAD", route_json)


def inject_route(cdp, ctx, route):
    result = parse_json_value(cdp.eval(build_spoof_js(route), context_id=ctx, await_promise=False))
    if not result or not result.get("ok"):
        raise RuntimeError(f"定位覆盖注入失败：{result}")
    bad = [name for name, ok in (result.get("patchResults") or {}).items() if not ok]
    if bad:
        raise RuntimeError("以下 wx 接口覆盖失败：" + ", ".join(bad))
    out(f"定位覆盖已注入：{result.get('points')} 个轨迹点。")
    return result


def verify_route(cdp, ctx, route):
    expression = r"""
new Promise(function(resolve, reject){
  try {
    var out = {};
    wx.getLocation({type:'gcj02', success:function(loc){
      try {
        out.location = {latitude: loc.latitude, longitude: loc.longitude};
        var ps = getCurrentPages(); var p = ps[ps.length-1];
        var m = p && p.$vm && p.$vm.$refs && p.$vm.$refs.map;
        if (!m) { resolve(JSON.stringify(out)); return; }
        m._locationInPolygon().then(function(ok){ out.inPolygon = !!ok; resolve(JSON.stringify(out)); }).catch(function(){ out.inPolygon = false; resolve(JSON.stringify(out)); });
      } catch(e) { reject(e); }
    }, fail:function(e){ reject(new Error(JSON.stringify(e))); }});
  } catch(e) { reject(e); }
})
"""
    value = parse_json_value(cdp.eval(expression, context_id=ctx, await_promise=True, timeout=15))
    if not value or value.get("error"):
        raise RuntimeError(f"定位校验失败：{value}")
    loc = value.get("location") or {}
    out(f"定位校验：当前点 {loc.get('latitude')}, {loc.get('longitude')}，范围判定={value.get('inPolygon')}")
    if value.get("inPolygon") is False:
        raise RuntimeError("当前点不在目标活动范围内，已停止开始流程。")
    return value


def query_routes(cdp, ctx):
    expression = r"""
new Promise(function(resolve, reject){
  try {
    var tk = wx.getStorageSync('user_wx_token');
    wx.request({
      url:'__BASE_URL__/api/applet/soprt/user/check/rules',
      method:'POST', header:{au:tk}, data:{},
      success:function(r){
        var b = r.data || {};
        var x = (b.data && b.data.bean) || {};
        resolve(JSON.stringify({code:b.code, msg:b.msg, completeNum:Number(x.completeNum), milage:Number(x.milage), timeRule:x.timeRule}));
      },
      fail:function(e){ reject(new Error(JSON.stringify(e))); }
    });
  } catch(e) { reject(e); }
})
"""
    return parse_json_value(cdp.eval(expression.replace("__BASE_URL__", BASE_URL), context_id=ctx, await_promise=True, timeout=15))


def query_list(cdp, ctx):
    expression = r"""
new Promise(function(resolve, reject){
  try {
    var tk = wx.getStorageSync('user_wx_token');
    wx.request({
      url:'__BASE_URL__/api/applet/soprt/list',
      method:'POST', header:{au:tk}, data:{currentPage:1,pageSize:5},
      success:function(r){
        var b = r.data || {};
        var d = b.data || {};
        var list = (d.list || []).map(function(x){
          return {id:x.id, state:x.sportState, finish:x.finishTime, start:x.startTime,
                  milage:x.sportMilage, expend:x.expendTime};
        });
        resolve(JSON.stringify({code:b.code, msg:b.msg, list:list}));
      },
      fail:function(e){ reject(new Error(JSON.stringify(e))); }
    });
  } catch(e) { reject(e); }
})
"""
    return parse_json_value(cdp.eval(expression.replace("__BASE_URL__", BASE_URL), context_id=ctx, await_promise=True, timeout=15))


def trigger_start(cdp, ctx):
    expression = r"""
(function(){
  var ps = getCurrentPages(); var p = ps[ps.length - 1];
  if (!p || !p.$vm) return 'no-page';
  p.$vm.handleSportStart();
  return 'start-called';
})()
"""
    result = cdp.eval(expression, context_id=ctx, await_promise=False, timeout=10)
    out(f"起始动作：{result}")


def trigger_end(cdp, ctx):
    expression = r"""
(function(){
  var ps = getCurrentPages(); var p = ps[ps.length - 1];
  if (!p || !p.$vm) return 'no-page';
  if (p.data.sportStatus !== 'over') return 'not-over:' + p.data.sportStatus;
  p.$vm.handlePauseStop(1, '正常结束');
  return 'end-called';
})()
"""
    result = cdp.eval(expression, context_id=ctx, await_promise=False, timeout=10)
    out(f"结束动作：{result}")
    return result


def restore_spoof(cdp, ctx):
    try:
        result = cdp.eval(
            "(function(){var s=globalThis.__sportSpoof; if(!s) return 'none'; if(typeof s.restore==='function') return s.restore(); return 'no-restore';})()",
            context_id=ctx,
            await_promise=False,
            timeout=5,
        )
        out(f"定位覆盖已撤销：{result}")
    except Exception:
        pass


def wait_for_state(cdp, ctx, predicate, timeout=None, interval=1.0):
    deadline = time.monotonic() + timeout if timeout else None
    while True:
        state = read_page(cdp, ctx)
        if state and predicate(state):
            return state
        if deadline and time.monotonic() >= deadline:
            return state
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="只连接、切换页面、注入并验证路线，不开始运动")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if not APPID or not BASE_URL:
        out("请先在 config.json 中填写你自己的 appid 和 base_url。")
        return 1
    if not ROUTE_FILE.exists():
        out(f"找不到路线文件：{ROUTE_FILE.name}。请替换为你自己的路线文件。")
        return 1
    route = json.loads(ROUTE_FILE.read_text(encoding="utf-8"))

    if not ensure_weixin_running():
        return 1
    if not ensure_debugger():
        return 1

    cdp = None
    ctx = None
    keep_awake(True)
    try:
        cdp, ctx = wait_for_miniapp()
        state = switch_to_sport(cdp, ctx)
        if state is None:
            out(f"没有进入运动首页，请先打开{DISPLAY_NAME}并完成登录。")
            return 1

        for _ in range(40):
            state = read_page(cdp, ctx)
            if state and state.get("rulesLoaded") and state.get("status") is not None:
                break
            time.sleep(0.5)
        state = read_page(cdp, ctx)
        if not state or not state.get("rulesLoaded"):
            out("运动规则尚未加载。请保持小程序页面在前台，稍后重试。")
            return 1
        if state.get("route") != SPORT_ROUTE:
            out(f"当前页面不是运动首页：{state.get('route')}")
            return 1
        if state.get("status") != "default":
            out(f"当前运动状态是 {state.get('status')}，请先结束或关闭上一次未完成运动。")
            return 1
        if state.get("sportType") != 1:
            try:
                cdp.eval("getCurrentPages().slice(-1)[0].$vm.handleSportTypeChange(1)", context_id=ctx, await_promise=False)
                time.sleep(1)
                state = read_page(cdp, ctx)
            except Exception:
                pass
        if state.get("sportType") != 1:
            out("当前不是“日常考勤”页面，请在运动首页选择日常考勤后重试。")
            return 1
        if not window_time_ok(state.get("limitTime")):
            out(f"当前时间不在规则允许的锻炼时段：{state.get('limitTime')}")
            return 1

        initial = query_routes(cdp, ctx)
        if not initial or initial.get("code") != 0:
            out(f"读取学期规则失败：{initial}")
            return 1
        out(f"学期已完成次数：{initial.get('completeNum')}；本次使用操场跑道环线，圈长约 {route.get('lap_length_m')} 米。")

        if state.get("spoof"):
            restore_spoof(cdp, ctx)
        inject_route(cdp, ctx, route)
        verify_route(cdp, ctx, route)

        if args.dry_run:
            out("干运行完成：已注入并验证跑道路线，没有开始运动。")
            restore_spoof(cdp, ctx)
            return 0

        out("")
        out("准备开始：点击开始后会弹出文件选择框，请在框里选择一张你本人的正面照片。")
        out("选好后，小程序会自动倒计时并开始运动；请保持小程序窗口和小程序本身打开。")
        beep()
        trigger_start(cdp, ctx)

        start_seen = False
        start_id = None
        deadline = time.monotonic() + 300
        last_prompt = 0.0
        while time.monotonic() < deadline:
            state = read_page(cdp, ctx)
            if not state:
                time.sleep(1)
                continue
            status = state.get("status")
            if status in ("before", "sporting"):
                start_seen = True
                start_id = state.get("sid")
                break
            if state.get("route") != SPORT_ROUTE:
                out(f"页面被切走了：{state.get('route')}")
                return 1
            if time.monotonic() - last_prompt > 20:
                out("等待在文件选择框中选择开始照片……")
                last_prompt = time.monotonic()
            time.sleep(1)

        if not start_seen:
            out("开始流程没有完成。若文件选择框被取消，请重新运行脚本。")
            return 1
        out(f"开始照片已提交，运动记录编号 {start_id}，等待 3 秒倒计时。")
        state = wait_for_state(cdp, ctx, lambda s: s.get("status") == "sporting", timeout=20)
        if not state or state.get("status") != "sporting":
            out(f"未能进入运动状态：{state.get('status') if state else 'unknown'}")
            return 1

        out("运动开始。自动轨迹驱动已启动，请保持窗口打开。")
        interval = float(route.get("interval_ms", 1600)) / 1000.0
        next_time = time.monotonic() + interval
        last_report = 0.0

        while True:
            state = read_page(cdp, ctx)
            if not state:
                time.sleep(1)
                continue
            status = state.get("status")
            if status == "over" or state.get("over") or status == "default":
                break
            if status not in ("sporting", "before"):
                out(f"运动状态变化：{status}")
                time.sleep(1)
                continue

            now = time.monotonic()
            if now < next_time:
                time.sleep(min(next_time - now, 0.5))
                continue

            emit = parse_json_value(
                cdp.eval("globalThis.__sportSpoof && globalThis.__sportSpoof.emitNext()", context_id=ctx, await_promise=False, timeout=5)
            )
            if not emit:
                out("轨迹已耗尽，提前结束驱动。")
                break
            next_time += interval
            if next_time < now - interval:
                next_time = now + interval

            state = read_page(cdp, ctx) or {}
            dist = float(state.get("dist") or 0)
            secs = float(state.get("time") or 0) / 1000.0
            if dist - last_report >= 100 or secs - last_report >= 30:
                pace = (secs / dist * 1000.0) if dist > 0 else 0
                out(f"进度：{dist:.0f}/4000 米，{int(secs // 60)}分{int(secs % 60):02d}秒，配速约 {pace:.0f} 秒/公里。")
                last_report = secs

        state = read_page(cdp, ctx)
        if not state or state.get("route") != SPORT_ROUTE:
            out("运动页面已不再当前页，无法自动结束。")
            return 1
        if state.get("status") == "default":
            out("运动已经结束（可能由你手动结束）。下面核对服务器记录。")
        else:
            out("已达标。准备自动结束，请在弹出文件选择框中选择结束照片。")
            beep()
            trigger_end(cdp, ctx)
            state = wait_for_state(cdp, ctx, lambda s: s.get("status") == "default", timeout=300)
            if state.get("status") != "default":
                out("结束流程没有完成。若文件选择框被取消，请重新运行脚本。")
                return 1

        final = None
        for _ in range(15):
            final = query_list(cdp, ctx)
            found = None
            if final and final.get("code") == 0:
                for rec in final.get("list", []):
                    if rec.get("id") == start_id:
                        found = rec
                        break
            if found and found.get("state") == 9:
                final_rec = found
                break
            time.sleep(1)
        else:
            out(f"服务器记录尚未确认完成：{final}")
            return 1

        new_rules = query_routes(cdp, ctx)
        out("")
        out("本次运动已完成：")
        out(f"  里程：{final_rec.get('milage')} 米")
        out(f"  用时：{final_rec.get('expend')} 秒")
        out(f"  开始：{final_rec.get('start')}")
        out(f"  结束：{final_rec.get('finish')}")
        if new_rules and new_rules.get("code") == 0:
            out(f"  本学期完成次数：{new_rules.get('completeNum')}（开始前 {initial.get('completeNum')}）")
        out("定位覆盖已撤销；调试桥保持运行。")
        return 0
    except KeyboardInterrupt:
        out("已中断。")
        return 1
    except Exception as exc:
        out(f"出错：{exc}")
        return 1
    finally:
        if cdp and ctx:
            try:
                restore_spoof(cdp, ctx)
            except Exception:
                pass
        if cdp:
            cdp.close()
        keep_awake(False)


if __name__ == "__main__":
    sys.exit(main())
