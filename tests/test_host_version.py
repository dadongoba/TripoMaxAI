"""版本闸门的离线单测（无 pymxs、无 Max）。

2025+ 必须显式拒绝：那版本的 menuMan 是静默 stub，菜单不出现也不报错，
用户看到的是「装成功但打不开面板」。这条规则只能靠测试钉住，真机发现不了
（没有报错可看）。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tripo_max_ai.domain import WorkflowError  # noqa: E402
from tripo_max_ai.host import check_max_build  # noqa: E402


class MaxBuildGateTests(unittest.TestCase):

    def test_max_2024_allowed(self):
        check_max_build(26000)  # 不抛就是通过

    def test_older_versions_rejected(self):
        for build in (25000, 24000):
            with self.subTest(build=build):
                with self.assertRaises(WorkflowError) as ctx:
                    check_max_build(build)
                self.assertIn("2024", str(ctx.exception))

    def test_2025_and_newer_rejected_with_explicit_reason(self):
        # 关键：错误文案必须说清「需要 CUI 菜单后端」，否则用户会以为是环境问题
        # 反复重装。
        for build in (27000, 28000, 29000):
            with self.subTest(build=build):
                with self.assertRaises(WorkflowError) as ctx:
                    check_max_build(build)
                self.assertIn("只支持 3ds Max 2024", str(ctx.exception))
                self.assertIn("CUI", str(ctx.exception))
                self.assertIn(str(build), str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
