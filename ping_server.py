from flask import Flask, jsonify, request
import atexit
from collections import defaultdict, deque, OrderedDict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import hmac
import ipaddress
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from threading import BoundedSemaphore, Lock
import time


def _application_dir():
    """返回源码或打包后可执行文件所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APPLICATION_DIR = _application_dir()
configured_path = os.environ.get("PING_SERVER_CONFIG")
CONFIG_PATH = (
    Path(configured_path).expanduser().resolve()
    if configured_path
    else APPLICATION_DIR / "config.json"
)
if not CONFIG_PATH.exists() and not configured_path:
    CONFIG_PATH = APPLICATION_DIR / "config.example.json"

with CONFIG_PATH.open("r", encoding="utf-8-sig") as f:
    config = json.load(f)

base_server_name = str(config.get("base_server_name", "DefaultServer"))
host = str(config.get("host", "0.0.0.0"))
port = int(config.get("port", 5000))
log_file = Path(config.get("log_file", "ping_server.log"))
if not log_file.is_absolute():
    log_file = APPLICATION_DIR / log_file
log_level = str(config.get("log_level", "INFO")).upper()
max_ping_count = int(config.get("max_ping_count", 10))
ping_timeout_ms = int(config.get("ping_timeout_ms", 1000))
max_concurrent_requests = int(config.get("max_concurrent_requests", 10))
rate_limit_per_minute = int(config.get("rate_limit_per_minute", 60))
neighbor_check_enabled = bool(config.get("neighbor_check_enabled", True))
neighbor_scan_prefix_length = int(config.get("neighbor_scan_prefix_length", 24))
neighbor_scan_max_attempts = int(config.get("neighbor_scan_max_attempts", 100))
neighbor_scan_max_workers = int(config.get("neighbor_scan_max_workers", 20))
neighbor_scan_success_target = int(config.get("neighbor_scan_success_target", 3))
neighbor_scan_ping_timeout_ms = int(config.get("neighbor_scan_ping_timeout_ms", 800))
neighbor_scan_deadline_seconds = float(config.get("neighbor_scan_deadline_seconds", 5))
neighbor_scan_completion_grace_ms = int(
    config.get("neighbor_scan_completion_grace_ms", 50)
)
neighbor_scan_cache_seconds = float(config.get("neighbor_scan_cache_seconds", 30))
neighbor_scan_max_concurrent_scans = int(
    config.get("neighbor_scan_max_concurrent_scans", 1)
)
api_key = str(config.get("api_key") or "")

if max_ping_count <= 0:
    raise ValueError("max_ping_count 必须是正整数")
if ping_timeout_ms <= 0:
    raise ValueError("ping_timeout_ms 必须是正整数")
if max_concurrent_requests <= 0:
    raise ValueError("max_concurrent_requests 必须是正整数")
if rate_limit_per_minute < 0:
    raise ValueError("rate_limit_per_minute 不能是负数")
if not 16 <= neighbor_scan_prefix_length <= 30:
    raise ValueError("neighbor_scan_prefix_length 必须在16到30之间")
if not 1 <= neighbor_scan_max_attempts <= 1024:
    raise ValueError("neighbor_scan_max_attempts 必须在1到1024之间")
if not 1 <= neighbor_scan_max_workers <= 64:
    raise ValueError("neighbor_scan_max_workers 必须在1到64之间")
if not 1 <= neighbor_scan_success_target <= neighbor_scan_max_attempts:
    raise ValueError("neighbor_scan_success_target 必须是有效的成功目标数")
if neighbor_scan_ping_timeout_ms <= 0:
    raise ValueError("neighbor_scan_ping_timeout_ms 必须是正整数")
if not 0 < neighbor_scan_deadline_seconds <= 30:
    raise ValueError("neighbor_scan_deadline_seconds 必须在0到30秒之间")
if not 0 <= neighbor_scan_completion_grace_ms <= 500:
    raise ValueError("neighbor_scan_completion_grace_ms 必须在0到500之间")
if neighbor_scan_cache_seconds < 0:
    raise ValueError("neighbor_scan_cache_seconds 不能是负数")
if neighbor_scan_max_concurrent_scans <= 0:
    raise ValueError("neighbor_scan_max_concurrent_scans 必须是正整数")

raw_neighbor_reference_ips = config.get("neighbor_reference_ips", [])
if raw_neighbor_reference_ips is None:
    raw_neighbor_reference_ips = []
if not isinstance(raw_neighbor_reference_ips, list) or not all(
    isinstance(ip, str) for ip in raw_neighbor_reference_ips
):
    raise ValueError("neighbor_reference_ips 必须是 IPv4 字符串列表")
try:
    neighbor_reference_ips = tuple(
        str(ipaddress.IPv4Address(ip)) for ip in raw_neighbor_reference_ips
    )
except ipaddress.AddressValueError as exc:
    raise ValueError(f"neighbor_reference_ips 包含无效 IPv4 地址: {exc}") from exc

raw_allowed_cidrs = config.get("allowed_target_cidrs", [])
if raw_allowed_cidrs is None:
    raw_allowed_cidrs = []
if not isinstance(raw_allowed_cidrs, list) or not all(
    isinstance(cidr, str) for cidr in raw_allowed_cidrs
):
    raise ValueError("allowed_target_cidrs 必须是 CIDR 字符串列表")
try:
    allowed_target_networks = tuple(
        ipaddress.ip_network(cidr, strict=False) for cidr in raw_allowed_cidrs
    )
except ValueError as exc:
    raise ValueError(f"allowed_target_cidrs 包含无效 CIDR: {exc}") from exc

testing_mode = config.get("testing", False) or os.environ.get("PING_SERVER_TESTING") == "1"
stream_handler = logging.StreamHandler()
handlers = [stream_handler]
if not testing_mode:
    handlers.insert(
        0,
        RotatingFileHandler(
            log_file,
            maxBytes=int(config.get("log_max_bytes", 5 * 1024 * 1024)),
            backupCount=int(config.get("log_backup_count", 3)),
            encoding="utf-8",
        ),
    )
formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
for handler in handlers:
    handler.setFormatter(formatter)
logging.basicConfig(
    level=getattr(logging, log_level, logging.INFO),
    handlers=handlers,
)
logger = logging.getLogger(__name__)


def close_log_handlers():
    for handler in logging.root.handlers:
        handler.close()


atexit.register(close_log_handlers)

if not api_key:
    logger.warning("API key 未配置：当前处于兼容模式，旧客户端无需认证")
if not allowed_target_networks:
    logger.warning("allowed_target_cidrs 未配置：当前处于兼容模式，允许探测任意合法 IP")

request_slots = BoundedSemaphore(max_concurrent_requests)
neighbor_scan_slots = BoundedSemaphore(neighbor_scan_max_concurrent_scans)
neighbor_cache_lock = Lock()
neighbor_scan_cache = {}
rate_limit_lock = Lock()
request_timestamps = defaultdict(deque)

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False


def _rate_limit_exceeded(client_address):
    if rate_limit_per_minute == 0:
        return False
    now = time.monotonic()
    cutoff = now - 60.0
    key = client_address or "unknown"
    with rate_limit_lock:
        timestamps = request_timestamps[key]
        while timestamps and timestamps[0] <= cutoff:
            timestamps.popleft()
        if len(timestamps) >= rate_limit_per_minute:
            return True
        timestamps.append(now)
        return False


def _ping_command(ip, count, timeout_ms):
    if sys.platform.startswith("win"):
        return ["ping", "-n", str(count), "-w", str(timeout_ms), ip]
    timeout_seconds = max(1, (timeout_ms + 999) // 1000)
    return ["ping", "-c", str(count), "-W", str(timeout_seconds), ip]


def _loss_percent(output, count):
    percent_match = re.search(r"\((\d+)\s*%", output, re.IGNORECASE)
    if percent_match:
        return min(100, int(percent_match.group(1)))

    lost_match = re.search(r"(?:丢失|Lost)\s*=\s*(\d+)", output, re.IGNORECASE)
    if lost_match:
        return min(100, round(int(lost_match.group(1)) * 100 / count))
    return None


def _received_count(output):
    match = re.search(r"(?:已接收|Received)\s*=\s*(\d+)", output, re.IGNORECASE)
    return int(match.group(1)) if match else None


def _delays(output):
    matches = re.findall(
        r"(?:时间|time)\s*([=<])\s*(\d+)\s*ms",
        output,
        re.IGNORECASE,
    )
    return [0 if operator == "<" else int(value) for operator, value in matches]


def _failed_ping_result(ip, count, message, loss="N/A"):
    return {
        "是否可达": False,
        "Ping包目标IP": ip,
        "ping次数": count,
        "消息": message,
        "丢包率": loss,
    }


def ping_host(ip, count=10, timeout_ms=None):
    """执行单个 Ping 测试；不会扫描目标所在网段。"""
    logger.debug("开始ping测试: IP=%s, 次数=%s", ip, count)
    effective_timeout_ms = timeout_ms if timeout_ms is not None else ping_timeout_ms
    process_timeout = max(1.0, count * effective_timeout_ms / 1000.0 + 0.75)
    try:
        result = subprocess.run(
            _ping_command(ip, count, effective_timeout_ms),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=process_timeout,
        )
    except subprocess.TimeoutExpired:
        return _failed_ping_result(ip, count, "执行ping命令超时")
    except (OSError, ValueError) as exc:
        logger.error("执行ping命令失败: %s", exc)
        return _failed_ping_result(ip, count, f"执行ping命令失败: {exc}")

    output = "\n".join(part for part in (result.stdout, result.stderr) if part)
    loss = _loss_percent(output, count)
    delays = _delays(output)
    received = _received_count(output)
    reachable = bool(delays) or (received is not None and received > 0)

    if loss == 100:
        return _failed_ping_result(ip, count, "丢包率为100%", "100%")
    if not reachable:
        if result.returncode != 0:
            return _failed_ping_result(
                ip,
                count,
                "无法访问目标主机或请求超时",
                f"{loss}%" if loss is not None else "N/A",
            )
        return _failed_ping_result(
            ip,
            count,
            "无法可靠解析ping命令输出",
            f"{loss}%" if loss is not None else "N/A",
        )

    if loss is None:
        loss = max(0, round((count - (received or len(delays))) * 100 / count))

    logger.debug("ping测试成功: IP=%s, 丢包率=%s%%, 延迟=%s", ip, loss, delays)
    return {
        "是否可达": True,
        "Ping包目标IP": ip,
        "ping次数": count,
        "丢包率": f"{loss}%",
        "最小延迟": min(delays) if delays else None,
        "最大延迟": max(delays) if delays else None,
        "平均延迟": sum(delays) // len(delays) if delays else None,
    }


def _same_subnet_candidates(ip):
    target = ipaddress.IPv4Address(ip)
    network = ipaddress.IPv4Network(
        f"{target}/{neighbor_scan_prefix_length}", strict=False
    )
    yielded = set()

    for reference_ip in neighbor_reference_ips:
        reference = ipaddress.IPv4Address(reference_ip)
        if reference in network and reference != target:
            value = str(reference)
            yielded.add(value)
            yield value

    for candidate in network.hosts():
        if candidate == target:
            continue
        value = str(candidate)
        if value in yielded:
            continue
        yielded.add(value)
        yield value


def scan_same_subnet(ip, candidate_ips=None):
    """渐进式探测同一 IPv4 网段，最多保持指定数量的在途任务。"""
    started_at = time.monotonic()
    base_result = {
        "reachable_ips": [],
        "attempted_count": 0,
        "submitted_count": 0,
        "duration_ms": 0,
        "timed_out": False,
        "skipped_reason": None,
    }
    if not neighbor_check_enabled:
        return {**base_result, "skipped_reason": "disabled"}

    try:
        target = ipaddress.ip_address(ip)
    except ValueError:
        return {**base_result, "skipped_reason": "invalid_ip"}
    if target.version != 4:
        return {**base_result, "skipped_reason": "ipv6_not_supported"}

    use_cache = candidate_ips is None and neighbor_scan_cache_seconds > 0
    cache_key = str(target)
    if use_cache:
        with neighbor_cache_lock:
            cached = neighbor_scan_cache.get(cache_key)
            if cached and started_at - cached[0] <= neighbor_scan_cache_seconds:
                return dict(cached[1])
            neighbor_scan_cache.pop(cache_key, None)

    if not neighbor_scan_slots.acquire(blocking=False):
        return {**base_result, "skipped_reason": "scan_busy"}

    reachable_ips = []
    submitted_count = 0
    executed_count = 0
    executed_count_lock = Lock()
    timed_out = False
    candidates = iter(
        candidate_ips if candidate_ips is not None else _same_subnet_candidates(ip)
    )
    pending = {}
    executor = ThreadPoolExecutor(max_workers=neighbor_scan_max_workers)

    def run_candidate(candidate):
        nonlocal executed_count
        with executed_count_lock:
            executed_count += 1
        return ping_host(candidate, 1, neighbor_scan_ping_timeout_ms)

    def submit_next():
        nonlocal submitted_count
        if submitted_count >= neighbor_scan_max_attempts:
            return False
        try:
            candidate = str(next(candidates))
        except StopIteration:
            return False
        future = executor.submit(run_candidate, candidate)
        pending[future] = candidate
        submitted_count += 1
        return True

    try:
        for _ in range(neighbor_scan_max_workers):
            if not submit_next():
                break

        deadline = started_at + neighbor_scan_deadline_seconds
        while pending and len(reachable_ips) < neighbor_scan_success_target:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            completed, _ = wait(
                tuple(pending),
                timeout=remaining,
                return_when=FIRST_COMPLETED,
            )
            if not completed:
                timed_out = True
                break

            unfinished = tuple(future for future in pending if future not in completed)
            grace_seconds = min(
                neighbor_scan_completion_grace_ms / 1000.0,
                max(0.0, deadline - time.monotonic()),
            )
            if unfinished and grace_seconds > 0:
                completed_during_grace, _ = wait(
                    unfinished,
                    timeout=grace_seconds,
                )
                completed = set(completed) | completed_during_grace

            for future in completed:
                candidate = pending.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    logger.error("扫描IP %s 时发生错误: %s", candidate, exc)
                else:
                    if result.get("是否可达"):
                        reachable_ips.append(candidate)
                        if len(reachable_ips) >= neighbor_scan_success_target:
                            break
            if len(reachable_ips) < neighbor_scan_success_target:
                while len(pending) < neighbor_scan_max_workers and submit_next():
                    pass
    finally:
        for future in pending:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        neighbor_scan_slots.release()

    result = {
        "reachable_ips": reachable_ips[:neighbor_scan_success_target],
        "attempted_count": executed_count,
        "submitted_count": submitted_count,
        "duration_ms": round((time.monotonic() - started_at) * 1000),
        "timed_out": timed_out,
        "skipped_reason": None,
    }
    logger.info(
        "同网段对照检查完成: target=%s, submitted=%s, attempted=%s, reachable=%s, duration_ms=%s, timed_out=%s",
        ip,
        submitted_count,
        executed_count,
        result["reachable_ips"],
        result["duration_ms"],
        timed_out,
    )
    if use_cache:
        with neighbor_cache_lock:
            neighbor_scan_cache[cache_key] = (time.monotonic(), dict(result))
    return result

@app.route('/ping', methods=['POST'])
def handle_ping():
    if api_key:
        supplied_key = request.headers.get("X-API-Key", "")
        authorization = request.headers.get("Authorization", "")
        if not supplied_key and authorization.lower().startswith("bearer "):
            supplied_key = authorization[7:].strip()
        if not supplied_key or not hmac.compare_digest(supplied_key, api_key):
            return jsonify({"消息": "未授权访问"}), 401

    if _rate_limit_exceeded(request.remote_addr):
        return jsonify({"消息": "请求过于频繁，请稍后重试"}), 429

    data = request.get_json(silent=True)
    logger.debug("Received ping request data: %s", data)

    # 验证必填参数
    if not isinstance(data, dict) or 'ip' not in data:
        logger.error("请求缺少IP地址参数")
        return jsonify({"错误": "IP地址是必填项"}), 400

    ip = data['ip']
    count = data.get('count', 4)

    if not isinstance(ip, str):
        logger.error("无效的IP地址类型: %s", type(ip).__name__)
        return jsonify({"消息": "无效的IP地址格式"}), 400
    ip = ip.strip()
    try:
        parsed_ip = ipaddress.ip_address(ip)
    except ValueError:
        logger.error("无效的IP地址格式: %s", ip)
        return jsonify({"消息": "无效的IP地址格式"}), 400

    if allowed_target_networks and not any(
        parsed_ip in network for network in allowed_target_networks
    ):
        return jsonify({"消息": "目标IP不在允许的网段内"}), 403

    # 验证ping次数
    try:
        if isinstance(count, bool):
            raise ValueError
        if isinstance(count, int):
            pass
        elif isinstance(count, str) and re.fullmatch(r"\+?\d+", count.strip()):
            count = int(count.strip())
        else:
            raise ValueError
        if count <= 0 or count > max_ping_count:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        logger.error("无效的ping次数: %s", data.get('count'))
        return jsonify({"消息": f"ping次数必须是1到{max_ping_count}之间的整数"}), 400

    if not request_slots.acquire(blocking=False):
        return jsonify({"消息": "服务器繁忙，请稍后重试"}), 429

    try:
        logger.debug("开始处理ping请求: %s", ip)
        result = ping_host(ip, count)
        neighbor_result = None
        if not result["是否可达"]:
            neighbor_result = scan_same_subnet(ip)
    finally:
        request_slots.release()

    try:
        server_name = socket.gethostname() or "UnknownHost"
    except OSError:
        server_name = "UnknownHost"
    combined_server_name = f"{base_server_name}：{server_name}"
    try:
        server_ip = socket.gethostbyname(server_name)
    except OSError:
        server_ip = "N/A"

    if not result["是否可达"]:
        reachable_ips = neighbor_result["reachable_ips"] if neighbor_result else []
        if reachable_ips:
            message = (
                f"IP: {ip} 无法ping通，同一网段的以下IP可以ping通："
                f"{', '.join(reachable_ips)}"
                f"（共检查{neighbor_result['attempted_count']}个地址）"
            )
        elif neighbor_result and neighbor_result["skipped_reason"]:
            message = f"IP: {ip} 无法ping通，未执行同一网段对照检查"
        else:
            attempted_count = neighbor_result["attempted_count"] if neighbor_result else 0
            message = (
                f"IP: {ip} 无法ping通，已检查同一网段{attempted_count}个地址，"
                "未找到可ping通的IP"
            )
        return jsonify(OrderedDict([
            ("测试服务器名称", combined_server_name),
            ("测试服务器IP", server_ip),
            ("Ping包目标IP", result["Ping包目标IP"]),
            ("是否可达", "否"),
            ("消息", message)
        ]))

    return jsonify(OrderedDict([
            ("测试服务器名称", combined_server_name),
            ("测试服务器IP", server_ip),
            ("Ping包目标IP", result["Ping包目标IP"]),
            ("是否可达", "是"),
            ("消息", f"IP: {result['Ping包目标IP']} 可以ping通，丢包率: {result['丢包率']}，ping次数: {count}，最小延迟: {result['最小延迟']}，最大延迟: {result['最大延迟']}，平均延迟: {result['平均延迟']}")
        ]))

if __name__ == "__main__":
    app.run(host=host, port=port, debug=False, use_reloader=False)
