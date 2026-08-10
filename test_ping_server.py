import ipaddress
import os
import subprocess
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["PING_SERVER_TESTING"] = "1"

import ping_server


def completed(stdout, returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


class PingParserTests(unittest.TestCase):
    @patch("ping_server.subprocess.run")
    def test_chinese_partial_loss_is_percentage(self, run):
        run.return_value = completed(
            "来自 192.0.2.1 的回复: 字节=32 时间=2ms TTL=64\n"
            "来自 192.0.2.1 的回复: 字节=32 时间<1ms TTL=64\n"
            "来自 192.0.2.1 的回复: 字节=32 时间=4ms TTL=64\n"
            "数据包: 已发送 = 4，已接收 = 3，丢失 = 1 (25% 丢失)"
        )

        result = ping_server.ping_host("192.0.2.1", 4)

        self.assertTrue(result["是否可达"])
        self.assertEqual(result["丢包率"], "25%")
        self.assertEqual(result["最小延迟"], 0)
        self.assertEqual(result["最大延迟"], 4)

    @patch("ping_server.subprocess.run")
    def test_english_output(self, run):
        run.return_value = completed(
            "Reply from 192.0.2.1: bytes=32 time=1ms TTL=64\n"
            "Reply from 192.0.2.1: bytes=32 time<1ms TTL=64\n"
            "Packets: Sent = 2, Received = 2, Lost = 0 (0% loss)"
        )

        result = ping_server.ping_host("192.0.2.1", 2)

        self.assertTrue(result["是否可达"])
        self.assertEqual(result["丢包率"], "0%")
        self.assertEqual(result["最小延迟"], 0)

    @patch("ping_server.subprocess.run")
    def test_total_loss(self, run):
        run.return_value = completed(
            "Packets: Sent = 4, Received = 0, Lost = 4 (100% loss)",
            returncode=1,
        )

        result = ping_server.ping_host("192.0.2.1", 4)

        self.assertFalse(result["是否可达"])
        self.assertEqual(result["丢包率"], "100%")

    @patch("ping_server.subprocess.run")
    def test_process_timeout_is_stable_failure(self, run):
        run.side_effect = subprocess.TimeoutExpired(["ping"], 2)

        result = ping_server.ping_host("192.0.2.1", 1)

        self.assertFalse(result["是否可达"])
        self.assertIn("超时", result["消息"])


class NeighborScanTests(unittest.TestCase):
    def candidate_ips(self, count=100):
        return [f"192.0.2.{index}" for index in range(1, count + 1)]

    @patch("ping_server.ping_host")
    def test_stops_after_three_reachable_hosts(self, ping):
        reachable = {"192.0.2.2", "192.0.2.7", "192.0.2.18"}
        ping.side_effect = lambda ip, _count, _timeout: {"是否可达": ip in reachable}

        result = ping_server.scan_same_subnet(
            "192.0.2.200", candidate_ips=self.candidate_ips()
        )

        self.assertEqual(len(result["reachable_ips"]), 3)
        self.assertLess(result["submitted_count"], 100)
        self.assertEqual(ping.call_count, result["attempted_count"])

    @patch("ping_server.ping_host", return_value={"是否可达": False})
    def test_never_submits_more_than_one_hundred(self, ping):
        result = ping_server.scan_same_subnet(
            "192.0.2.200", candidate_ips=self.candidate_ips(150)
        )

        self.assertEqual(result["submitted_count"], 100)
        self.assertEqual(result["attempted_count"], 100)
        self.assertEqual(ping.call_count, 100)
        self.assertEqual(result["reachable_ips"], [])

    def test_worker_concurrency_is_bounded_at_twenty(self):
        state_lock = threading.Lock()
        state = {"active": 0, "maximum": 0}

        def fake_ping(_ip, _count, _timeout):
            with state_lock:
                state["active"] += 1
                state["maximum"] = max(state["maximum"], state["active"])
            time.sleep(0.02)
            with state_lock:
                state["active"] -= 1
            return {"是否可达": False}

        with patch("ping_server.ping_host", side_effect=fake_ping):
            result = ping_server.scan_same_subnet(
                "192.0.2.200", candidate_ips=self.candidate_ips()
            )

        self.assertEqual(result["submitted_count"], 100)
        self.assertEqual(result["attempted_count"], 100)
        self.assertLessEqual(state["maximum"], 20)
        self.assertGreater(state["maximum"], 1)


class PingApiTests(unittest.TestCase):
    def setUp(self):
        ping_server.app.config["TESTING"] = True
        self.client = ping_server.app.test_client()

    def successful_result(self, ip, count):
        return {
            "是否可达": True,
            "Ping包目标IP": ip,
            "ping次数": count,
            "丢包率": "0%",
            "最小延迟": 1,
            "最大延迟": 2,
            "平均延迟": 1,
        }

    def test_import_does_not_start_server(self):
        self.assertIsNotNone(ping_server.app)

    @patch("ping_server.socket.gethostbyname", return_value="192.0.2.10")
    @patch("ping_server.socket.gethostname", return_value="probe-1")
    @patch("ping_server.ping_host")
    def test_success_response_keeps_legacy_fields(self, ping, _hostname, _hostbyname):
        ping.side_effect = self.successful_result

        response = self.client.post("/ping", json={"ip": "192.0.2.1", "count": 10})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.get_json()),
            {"测试服务器名称", "测试服务器IP", "Ping包目标IP", "是否可达", "消息"},
        )
        self.assertEqual(response.get_json()["是否可达"], "是")
        ping.assert_called_once_with("192.0.2.1", 10)

    @patch("ping_server.socket.gethostbyname", return_value="192.0.2.10")
    @patch("ping_server.socket.gethostname", return_value="probe-1")
    @patch("ping_server.ping_host")
    def test_default_count_is_four(self, ping, _hostname, _hostbyname):
        ping.side_effect = self.successful_result

        response = self.client.post("/ping", json={"ip": "192.0.2.1"})

        self.assertEqual(response.status_code, 200)
        ping.assert_called_once_with("192.0.2.1", 4)

    @patch("ping_server.socket.gethostbyname", return_value="N/A")
    @patch("ping_server.socket.gethostname", return_value="probe-1")
    @patch("ping_server.ping_host")
    def test_unreachable_ipv6_runs_only_one_ping(self, ping, _hostname, _hostbyname):
        ping.return_value = {
            "是否可达": False,
            "Ping包目标IP": "2001:db8::1",
            "ping次数": 1,
            "消息": "请求超时",
            "丢包率": "100%",
        }

        response = self.client.post("/ping", json={"ip": "2001:db8::1", "count": 1})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["是否可达"], "否")
        ping.assert_called_once_with("2001:db8::1", 1)

    @patch("ping_server.socket.gethostbyname", return_value="192.0.2.10")
    @patch("ping_server.socket.gethostname", return_value="probe-1")
    @patch(
        "ping_server.scan_same_subnet",
        return_value={
            "reachable_ips": ["192.0.2.2", "192.0.2.3", "192.0.2.4"],
            "attempted_count": 20,
            "duration_ms": 800,
            "timed_out": False,
            "skipped_reason": None,
        },
    )
    @patch("ping_server.ping_host")
    def test_unreachable_response_restores_neighbor_evidence(
        self, ping, _scan, _hostname, _hostbyname
    ):
        ping.return_value = {
            "是否可达": False,
            "Ping包目标IP": "192.0.2.100",
            "ping次数": 1,
            "消息": "请求超时",
            "丢包率": "100%",
        }

        response = self.client.post(
            "/ping", json={"ip": "192.0.2.100", "count": 1}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("同一网段的以下IP可以ping通", response.get_json()["消息"])
        self.assertIn("192.0.2.4", response.get_json()["消息"])

    def test_invalid_ip_and_count_boundaries(self):
        self.assertEqual(self.client.post("/ping", json={"ip": 123}).status_code, 400)
        self.assertEqual(
            self.client.post("/ping", json={"ip": "192.0.2.1", "count": 0}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/ping",
                json={"ip": "192.0.2.1", "count": ping_server.max_ping_count + 1},
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/ping", json={"ip": "192.0.2.1", "count": 1.5}).status_code,
            400,
        )

    @patch.object(ping_server, "api_key", "test-api-key")
    @patch("ping_server.ping_host")
    def test_optional_api_key(self, ping):
        denied = self.client.post("/ping", json={"ip": "192.0.2.1"})
        self.assertEqual(denied.status_code, 401)
        ping.assert_not_called()

        ping.side_effect = self.successful_result
        with patch("ping_server.socket.gethostname", return_value="probe-1"), patch(
            "ping_server.socket.gethostbyname", return_value="192.0.2.10"
        ):
            allowed = self.client.post(
                "/ping",
                json={"ip": "192.0.2.1"},
                headers={"X-API-Key": "test-api-key"},
            )
        self.assertEqual(allowed.status_code, 200)

    @patch.object(
        ping_server,
        "allowed_target_networks",
        (ipaddress.ip_network("198.51.100.0/24"),),
    )
    @patch("ping_server.ping_host")
    def test_optional_cidr_allowlist(self, ping):
        response = self.client.post("/ping", json={"ip": "192.0.2.1"})
        self.assertEqual(response.status_code, 403)
        ping.assert_not_called()

    @patch.object(ping_server, "request_slots")
    @patch("ping_server.ping_host")
    def test_busy_returns_429(self, ping, slots):
        slots.acquire.return_value = False

        response = self.client.post("/ping", json={"ip": "192.0.2.1"})

        self.assertEqual(response.status_code, 429)
        slots.release.assert_not_called()
        ping.assert_not_called()

    @patch("ping_server._rate_limit_exceeded", return_value=True)
    @patch("ping_server.ping_host")
    def test_rate_limit_returns_429(self, ping, _rate_limited):
        response = self.client.post("/ping", json={"ip": "192.0.2.1"})

        self.assertEqual(response.status_code, 429)
        ping.assert_not_called()


if __name__ == "__main__":
    unittest.main()
