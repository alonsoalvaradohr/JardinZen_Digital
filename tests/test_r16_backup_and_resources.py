#!/usr/bin/env python3
"""Unit tests for FASE 2 (backup_manager) and FASE 4 (resource_manager)."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

import backup_manager
import resource_manager


class TestBackupManager(unittest.TestCase):
    def test_online_sqlite_backup_and_recoverability(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "live.sqlite3"
            dst = Path(td) / "backups" / "live-snap.sqlite3"
            con = sqlite3.connect(str(src))
            con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
            con.execute("INSERT INTO t VALUES (1, 'árbol')")
            con.commit()
            con.close()

            res = backup_manager.online_sqlite_backup(src, dst)
            self.assertTrue(res["ok"])
            self.assertTrue(dst.is_file())
            self.assertTrue(Path(res["sidecar"]).is_file())
            self.assertEqual(res["verification"]["quick_check"], "ok")

    def test_duplicate_detection_and_controlled_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td)
            db1 = bdir / "index-20261113-a.sqlite3"
            db2 = bdir / "index-20261113-b.sqlite3"
            con = sqlite3.connect(str(db1))
            con.execute("CREATE TABLE x (k INT)")
            con.commit()
            con.close()
            db2.write_bytes(db1.read_bytes())

            inv = backup_manager.inventory_backups(bdir)
            self.assertEqual(len(inv["duplicate_groups"]), 1)

            dry = backup_manager.plan_controlled_cleanup(bdir, apply=False)
            self.assertEqual(dry["actions"][0]["action"], "DRY_RUN_DELETE")
            self.assertTrue(db1.exists() and db2.exists())

            applied = backup_manager.plan_controlled_cleanup(bdir, apply=True)
            self.assertEqual(applied["actions"][0]["action"], "DELETED")
            self.assertFalse(db1.exists())
            self.assertTrue(db2.exists())

    def test_forged_sha256_sidecar_never_authorizes_deletion(self):
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td)
            f1 = bdir / "a.bin"
            f2 = bdir / "b.bin"
            f1.write_bytes(b"content-one")
            f2.write_bytes(b"content-two-different")
            # Forged identical sidecars!
            fake = "0" * 64
            (bdir / "a.bin.sha256").write_text(f"{fake}  a.bin\n", encoding="utf-8")
            (bdir / "b.bin.sha256").write_text(f"{fake}  b.bin\n", encoding="utf-8")
            res = backup_manager.plan_controlled_cleanup(bdir, apply=True)
            self.assertEqual(res["actions"][0]["action"], "SKIP_HASH_MISMATCH")
            self.assertTrue(f1.exists() and f2.exists())

    def test_same_source_and_dest_rejected_and_empty_sidecar_safe(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "db.sqlite3"
            con = sqlite3.connect(str(src))
            con.execute("CREATE TABLE t (x INT)")
            con.commit()
            con.close()
            with self.assertRaises(ValueError):
                backup_manager.online_sqlite_backup(src, src)
            (Path(td) / "db.sqlite3.sha256").write_text("   \n", encoding="utf-8")
            inv = backup_manager.inventory_backups(Path(td))
            self.assertTrue(inv["ok"])
            self.assertEqual(inv["entry_count"], 2)


class TestResourceManager(unittest.TestCase):
    def test_hysteresis_avoids_oscillation(self):
        rm = resource_manager.ResourceManager()
        self.assertEqual(rm.update_pressure_state(4.0, False), "NORMAL")
        self.assertEqual(rm.update_pressure_state(2.4, False), "PRESSURE")
        # Between 2.6 and 3.2 stays in PRESSURE (hysteresis!)
        self.assertEqual(rm.update_pressure_state(2.9, False), "PRESSURE")
        # Exits only >= 3.2
        self.assertEqual(rm.update_pressure_state(3.3, False), "NORMAL")
        # Interactive heavy app forces PRESSURE even with 4 GB free
        self.assertEqual(rm.update_pressure_state(4.0, True), "PRESSURE")

    def test_control_plane_always_admitted_heavy_deferred(self):
        rm = resource_manager.ResourceManager()
        low_snap = {
            "memory": {"free_gb": 1.4},
            "power": {"power_source": "AC"},
            "workload": {"interactive_heavy_active": True},
            "pressure_mode": "CRITICAL",
        }
        cp = rm.admit_task("control_plane", snapshot=low_snap)
        self.assertTrue(cp["admitted"])
        heavy = rm.admit_task("heavy_batch", snapshot=low_snap)
        self.assertFalse(heavy["admitted"])
        self.assertEqual(heavy["action"], "DEFER")
        llm = rm.admit_task("local_llm", snapshot=low_snap)
        self.assertFalse(llm["admitted"])

    def test_battery_defers_heavy_batch(self):
        rm = resource_manager.ResourceManager()
        bat_snap = {
            "memory": {"free_gb": 6.0},
            "power": {"power_source": "battery"},
            "workload": {"interactive_heavy_active": False},
            "pressure_mode": "NORMAL",
        }
        res = rm.admit_task("heavy_batch", snapshot=bat_snap)
        self.assertFalse(res["admitted"])
        self.assertEqual(res["reason"], "battery_conservation_policy")


if __name__ == "__main__":
    unittest.main()
