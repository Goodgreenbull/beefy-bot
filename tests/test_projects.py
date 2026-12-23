import unittest
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from unittest.mock import AsyncMock, patch

from scanner import ScannerService, ScannerConfig, SQLiteState
from scanner.alerts import format_alert
from scanner.feeds import ClankerLaunchFeed
from scanner.models import Candidate, MarketSnapshot
from scanner.projects import deliver_project, project_tier

# Synthetic market observations, not reconstructed launch trades.
CA = "0xe103f172387c19f515e605d4fb64da1dbe0dcccc"


class Projects(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db = SQLiteState(":memory:")
        self.addCleanup(self.db.connection.close)
        self.service = ScannerService(ScannerConfig(), self.db)
        self.now = datetime.now(timezone.utc)
        self.c = Candidate("base", CA, "clanker", launch_at=self.now - timedelta(minutes=15),
                           name="<Rattle>")
        self.m = MarketSnapshot("base", CA, captured_at=self.now, pair_address="0x"+"1"*64,
                                source="dexscreener", market_cap_usd=42000, price_usd=.01,
                                liquidity_usd=12500, volume_5m_usd=7000, buys_5m=28,
                                sells_5m=9, social_links=1)
        self.result = self.service.scorer.score(self.c, self.m, [])
        self.result.eligible = False

    async def test_feed(self):
        feed = next(x for x in self.service.feeds if isinstance(x, ClankerLaunchFeed))
        rows = [{"contract_address": CA, "chain_id": n} for n in (1,8453)]
        with patch("scanner.feeds._get_json", return_value={"data": rows}):
            self.assertEqual([c.key for c in await feed.discover(None, self.db)], [self.c.key])

    def test_tiers(self):
        for age, tier in [(90,"LEAD"),(310,"MOMENTUM"),(1800,"LEAD")]:
            p = replace(self.m, captured_at=self.now - timedelta(seconds=age))
            self.assertEqual(project_tier(self.c,self.m,[p],self.now), tier)
        self.assertEqual(project_tier(self.c,self.m,[],self.now), "LEAD")

    def test_exclusions(self):
        for changes in (dict(raw={"hard_risk":True}),dict(sells_5m=0),dict(chain="other"),
                        dict(liquidity_usd=100),dict(source="fallback"),
                        dict(raw={"hard_risk":False,"security":{"is_honeypot":True}}),
                        dict(captured_at=self.now-timedelta(minutes=10))):
            self.assertIsNone(project_tier(self.c,replace(self.m,**changes),[],self.now))

    async def test_send(self):
        callback = AsyncMock(side_effect=RuntimeError)
        rows = [(self.c,self.m,self.result)]
        self.m.raw["project_tier"] = "LEAD"
        with self.assertRaises(RuntimeError):
            await deliver_project(self.db,callback,rows)
        callback.side_effect = None
        for tier, count in [("LEAD",1),("LEAD",0),("MOMENTUM",1),("LEAD",0)]:
            self.m.raw["project_tier"] = tier
            self.assertEqual(await deliver_project(self.db,callback,rows),count)
        msg = format_alert(*callback.call_args.args)
        self.assertIn("&lt;Rattle&gt;",msg)
        self.assertIn(CA,msg)
