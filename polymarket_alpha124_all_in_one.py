"""
========================================================================================
DOMINUS POLYMARKET ALPHA-124 EXPANSION + PROJECTIONS + TESTS (<1 MB AST-INVARIANT COMPANION BUNDLE)
Generated: 2026-11-21 02:26:41 UTC
Pairs with polymarket_all_in_one.txt (<1 MB) for tools enforcing a 1 MB per-file upload cap
Repository: C:/Users/Anton/source/repos/Dominus
========================================================================================

TABLE OF CONTENTS (Exact 1-Based Line Ranges & Raw Module Sizes):
  [01] systemd/polymarket-alpha124-shadow.service (Lines 30 - 66 | 1,139 B) :: Alpha-124 Unified Shadow systemd Unit
  [02] src/polymarket_research/directional_wfo_shadow_sleeves.py (Lines 67 - 489 | 72,784 B) :: v3.9.5 WFO Graduation Shadow Sleeves (SLEEVE_HYBRID_ZSPLIT_SHADOW & SLEEVE_BTC_5M_SNIPER_SHADOW)
  [03] src/polymarket_research/orderflow_wfo_simulators.py (Lines 490 - 803 | 67,237 B) :: v4.0 100ms Micro-Clip 4-Step Cascade Replay, D1 Latency-Skew WFO & Legging-Drag Parity Engine
  [04] src/polymarket_research/net_alpha_opportunity_engine.py (Lines 804 - 1,088 | 61,473 B) :: v4.0 Quote-Survival, Adaptive Maker/Taker Router, C1 Complete-Set & Capital-Efficiency Auction Engine
  [05] src/polymarket_research/weather_metar_engine.py (Lines 1,089 - 1,527 | 73,890 B) :: Option #1: 68-City Aviation METAR/SPECI + TAF Prior + 10s Sync Poll + W3 Weather Slate Arb
  [06] src/polymarket_research/barrier_onetouch_svi_engine.py (Lines 1,528 - 1,653 | 23,727 B) :: Option #2: Reflection-Principle Jump-SVI First-Passage One-Touch Barrier Pricer (Finalized 1m Wick Rule)
  [07] src/polymarket_research/multistrike_svi_scalper.py (Lines 1,654 - 1,831 | 33,496 B) :: Option #4: Deribit SVI Digital Pricer + Multi-Strike Ladder Monotonicity Box Scanner
  [08] src/polymarket_research/same_oracle_dominance_box.py (Lines 1,832 - 2,098 | 45,702 B) :: Option #7 (D1): Same-Oracle 15m vs 5m Chainlink 60s-TWAP Structural Dominance Box Engine
  [09] src/polymarket_research/exact_twap_lock_engine.py (Lines 2,099 - 2,160 | 13,478 B) :: Option #8 (S2): Final-45s 5m/15m Chainlink 60s-TWAP Kemna-Vorst Asian Variance + Student-t(df=5) Integral Lock
  [10] src/polymarket_research/tradfi_sports_zero_fee_engine.py (Lines 2,161 - 2,729 | 87,164 B) :: Zero-Fee Pyth Commodities/Metals/Equities (CM_B3/B2/U1), B4 Wick Lock, NBA Polish-Middle (SP1) & NegRisk (NR0)
  [11] src/polymarket_research/macro_counting_ctf_engine.py (Lines 2,730 - 3,187 | 69,663 B) :: Phase-2 Multi-Vertical Structural & Oracle Engine (TW1 xtracker, FED1 125-State LP, COND1 Oil-Senate, CTF Overround, AAA Gas, D2 12PM)
  [12] src/polymarket_research/uma_nba_endgame_engine.py (Lines 3,188 - 3,467 | 42,657 B) :: Evergreen On-Chain UMA Resolution Bond Harvester (BOND1) & 0%-Fee Live NBA Final-2m/Post-Buzzer Sniper (SP2)
  [13] src/polymarket_research/riskless_frontier_v2_engine.py (Lines 3,468 - 3,941 | 90,303 B) :: Riskless Frontier v2 Engine (NR2 Subset Convert + Free Tail, SP4 NBA Props, BOND2 Whitelisted MOOv2, SOC1 3-Way Soccer, LP1 Implication Matrix, API1 BO3 Esports)
  [14] src/polymarket_research/riskless_frontier_v3_engine.py (Lines 3,942 - 4,619 | 113,133 B) :: Riskless Frontier v3 Engine (NFL Exact Margin/Spread, Subperiod Clinch, Deadline Ladder, Tennis Retirement-Safe Corridor, Multi-Sport Post-Review Clinch)
  [15] src/polymarket_research/riskless_frontier_v4_engine.py (Lines 4,620 - 5,243 | 126,900 B) :: Riskless Frontier v4 Evergreen Engine (AFF1 Subperiod Collapse, SOC2 83-State Lattice, NFL_PRP1 Locks, SUM1 Frechet Triangles, CRY_INC1 Binance Inclusion, MKR_LOCK1)
  [16] src/polymarket_research/alpha_124_shadow_daemon.py (Lines 5,244 - 9,435 | 906,001 B) :: Unified Multi-Vertical Shadow Daemon (Crypto, Weather METAR/HKO, Pyth Commodities/Metals/Equities, Sports, UMA Bonds, Frontier v2/v3/v4)
"""

from __future__ import annotations

# ======================================================================================
# [01/16] MODULE: systemd/polymarket-alpha124-shadow.service
# PURPOSE: Alpha-124 Unified Shadow systemd Unit
# ======================================================================================

POLYMARKET_ALPHA124_SHADOW_SERVICE=r'''
[Unit]
Description=Polymarket Alpha-124 Unified Shadow Engine (#1 Weather + #2 Barrier + #4 Multi-Strike SVI + #7 Same-Oracle Dominance Boxes)
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
WorkingDirectory=/home/skybullet1987/quant_pipeline
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONMALLOC=malloc
Environment=MALLOC_ARENA_MAX=2
Environment=MALLOC_MMAP_THRESHOLD_=65536
Environment=MALLOC_TRIM_THRESHOLD_=65536
Environment=PM_DISABLE_SHADOW_M4_CATCHUP=1
Environment=PM_DISABLE_SHADOW_W2_TAKER=1
Environment=PM_UNQUARANTINE_S2_TWAP_LOCK=1
CPUWeight=50
IOWeight=200
Nice=10
OOMScoreAdjust=500
MemoryHigh=850M
MemoryMax=1050M
MemorySwapMax=0
ExecStart=/home/skybullet1987/quant_pipeline/venv/bin/python src/polymarket_research/alpha_124_shadow_daemon.py --riskless-bridge-only
Restart=always
RestartSec=10
KillSignal=SIGTERM
KillMode=process
TimeoutStopSec=15s
[Install]
WantedBy=default.target
'''
# ======================================================================================
# [02/16] MODULE: src/polymarket_research/directional_wfo_shadow_sleeves.py
# PURPOSE: v3.9.5 WFO Graduation Shadow Sleeves (SLEEVE_HYBRID_ZSPLIT_SHADOW & SLEEVE_BTC_5M_SNIPER_SHADOW)
# ======================================================================================

Z0=isinstance;Z5=Exception
import json;import math;import os;import random;import re;import time;from datetime import datetime,timezone;from pathlib import Path;from zoneinfo import ZoneInfo;from src.polymarket_research.exact_twap_lock_engine import should_suppress_final60s_twap_salvage;from src.polymarket_research.polymarket_live_executor import calculate_taker_fee;from src.polymarket_research.polymarket_live_harvester import evaluate_coinbase_venue_veto;from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz;SHADOW_INITIAL_CAPITAL=5e2;SHADOW_TICKET_USD=15.;SHADOW_ELASTIC_USD=12.;XAU_TICKET_USD=12.;MAX_MAKER_JOIN_QUEUE_USD=350.;TRANSIT_LATENCY_SEC=.5;MAKER_TTL_SEC=6.;SHIELD_DECAY_FRAC=.5;Z_TAKER_CUT=1.2;_NY_TZ=get_us_eastern_tz()
def compute_synthetic_xau_usd_anchor(binance_xau_usdt,coinbase_usdt_usd,swissquote_bid=.0,swissquote_ask=.0,max_basis_bps=2.5):
 e=float(binance_xau_usdt or.0);d=float(coinbase_usdt_usd or.0)
 if e<=.0:return{"valid":False,"reason":"INVALID_BINANCE_XAUUSDT","xau_usd":.0}
 if not(.98<=d<=1.02):return{"valid":False,"reason":"MISSING_OR_DEPEGGED_USDT_USD_RATE","xau_usd":.0}
 b=round(e*d,3);f,g=float(swissquote_bid or.0),float(swissquote_ask or.0);a=.0
 if f>.0 and g>=f:
  c=.5*(f+g);a=round(abs(b-c)/c*1e4,4)
  if a>float(max_basis_bps)+1e-6:return{"valid":False,"reason":"SWISSQUOTE_BASIS_DIVERGENCE","xau_usd":b,"swissquote_mid":round(c,3),"basis_bps":a}
 return{"valid":True,"reason":"OK","xau_usd":b,"basis_bps":a}
def is_xau_cme_blackout_or_inactive_session(ts_unix,enforce_active_session=True):
 d=datetime.fromtimestamp(float(ts_unix),tz=_NY_TZ);e=d.weekday();c=d.hour*60+d.minute
 if e==5 or(e==4 and c>=17*60)or(e==6 and c<18*60+15):return True,"CME_WEEKEND_CLOSURE"
 if 17*60<=c<18*60+15:return True,"CME_GLOBEX_MAINTENANCE_BLACKOUT"
 if enforce_active_session and os.environ.get("PM_DISABLE_XAU_SESSION_FILTER")!="1":
  b=(3*60<=c<=5*60);a=(8*60<=c<=13*60+30)
  if not(b or a):return True,"OUTSIDE_LONDON_COMEX_ACTIVE_SESSION"
 return False,"OK"
def _utc_now_str():return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
def _maker_rebate_20pct_usd(shares,px,fee_rate=.07):a=max(.01,min(.99,float(px)));return round(shares*.2*fee_rate*a*(1.-a),4)
def _walk_bids_vwap(raw_bids,target_shares,fallback_bid):
 if not raw_bids or target_shares<=0:return fallback_bid
 b=target_shares;a=.0
 for c in raw_bids:
  if not Z0(c,(list,tuple))or len(c)<2:continue
  e,f=float(c[0]or.0),float(c[1]or.0)
  if e<=0 or f<=0:continue
  d=min(b,f);a+=d*e;b-=d
  if b<=1e-6:break
 if b>1e-6:a+=b*max(.01,fallback_bid-.02)
 return round(a/target_shares,4)
def _bootstrap_prob_positive(pnls,n_boot=1000):
 n=len(pnls)
 if n<3:s=round(sum(pnls),2);return(1. if s>0 else.0),[s,s]
 c=random.Random(20261030);a=[]
 for _ in range(n_boot):a.append(sum(pnls[c.randrange(n)]for _ in range(n)))
 a.sort();e=round(a[int(.025*n_boot)],2);d=round(a[int(.975*n_boot)],2);b=round(sum(1 for x in a if x>0)/n_boot,4);return b,[e,d]
class DirectionalWfoShadowManager:
 def __init__(a,data_dir,latency_sec=TRANSIT_LATENCY_SEC,production_mode=False):a.data_dir=Path(data_dir);a.data_dir.mkdir(parents=True,exist_ok=True);a.latency_sec=max(.0,float(latency_sec));a.production_mode=bool(production_mode);a.hz_ledger_file=a.data_dir/"ledger_shadow_hybrid_zsplit.jsonl";a.hz_state_file=a.data_dir/"state_shadow_hybrid_zsplit.json";a.hz_trades=[];a.hz_settled_ids=set();a.hz_settled_markets=set();a.hz_open={};a.hz_pending={};a.hz_funnel={"signals_seen":0,"signals_evaluated":0,"maker_branch_queued":0,"taker_branch_queued":0,"maker_filled":0,"taker_fak_filled":0,"phase3a_rescue_filled":0,"shield_canceled":0,"complement_shield_canceled":0,"queue_depth_rejected":0,"ttl_expired_unfilled":0,"post_only_or_collapse_rejected":0};a.b5_ledger_file=a.data_dir/"ledger_shadow_btc_5m.jsonl";a.b5_state_file=a.data_dir/"state_shadow_btc_5m.json";a.b5_telem_file=a.data_dir/"polymarket_5m_telemetry_btc.jsonl";a.b5_trades=[];a.b5_settled_ids=set();a.b5_settled_markets=set();a.b5_open={};a.b5_pending={};a.b5_funnel={"ticks_scanned":0,"candidates_queued":0,"taker_filled":0,"transit_swept_or_shielded":0};a.s5_ledger_file=a.data_dir/"ledger_shadow_sol_5m.jsonl";a.s5_state_file=a.data_dir/"state_shadow_sol_5m.json";a.s5_telem_file=a.data_dir/"polymarket_5m_telemetry_sol.jsonl";a.s5_trades=[];a.s5_settled_ids=set();a.s5_settled_markets=set();a.s5_open={};a.s5_pending={};a.s5_funnel={"ticks_scanned":0,"candidates_queued":0,"taker_filled":0,"transit_swept_or_shielded":0};a.xau_ledger_file=a.data_dir/"ledger_shadow_xau_15m.jsonl";a.xau_state_file=a.data_dir/"state_shadow_xau_15m.json";a.xau_telem_file=a.data_dir/"polymarket_15m_telemetry_xau.jsonl";a.xau_trades=[];a.xau_settled_ids=set();a.xau_settled_markets=set();a.xau_open={};a.xau_pending={};a.xau_funnel={"ticks_scanned":0,"cme_or_session_blocked":0,"basis_or_anchor_rejected":0,"maker_queued":0,"maker_filled":0,"shield_or_comp_canceled":0,"queue_depth_rejected":0,"ttl_expired_unfilled":0};a.b5_file_pos=a.b5_telem_file.stat().st_size if a.b5_telem_file.exists()else 0;a.s5_file_pos=a.s5_telem_file.stat().st_size if a.s5_telem_file.exists()else 0;a.xau_file_pos=a.xau_telem_file.stat().st_size if a.xau_telem_file.exists()else 0;a.t15_btc_file=a.data_dir/"polymarket_15m_telemetry_btc.jsonl";a.t15_eth_file=a.data_dir/"polymarket_15m_telemetry_eth.jsonl";a.t1h_btc_file=a.data_dir/"polymarket_hourly_telemetry.jsonl";a.t1h_eth_file=a.data_dir/"polymarket_hourly_telemetry_eth.jsonl";a.t15_btc_pos=a.t15_btc_file.stat().st_size if a.t15_btc_file.exists()else 0;a.t15_eth_pos=a.t15_eth_file.stat().st_size if a.t15_eth_file.exists()else 0;a.t1h_btc_pos=a.t1h_btc_file.stat().st_size if a.t1h_btc_file.exists()else 0;a.t1h_eth_pos=a.t1h_eth_file.stat().st_size if a.t1h_eth_file.exists()else 0;a._btc_sigma_1h=.0048;a._btc_last_1m_bkt=0;a._btc_last_1m_spot=.0;a._sol_sigma_1h=.009;a._sol_last_1m_bkt=0;a._sol_last_1m_spot=.0;a._xau_sigma_1h=.0022;a._xau_last_1m_bkt=0;a._xau_last_1m_spot=.0;a._last_state_flush_ts=.0;a._load_ledgers();a.save_states()
 def _load_ledgers(a):
  for m,d,g,i in((a.hz_ledger_file,a.hz_trades,a.hz_settled_ids,a.hz_settled_markets),(a.b5_ledger_file,a.b5_trades,a.b5_settled_ids,a.b5_settled_markets),(a.s5_ledger_file,a.s5_trades,a.s5_settled_ids,a.s5_settled_markets),(a.xau_ledger_file,a.xau_trades,a.xau_settled_ids,a.xau_settled_markets)):
   if not m.exists():continue
   try:
    with open(m,"r",encoding="utf-8",errors="ignore")as f:
     for r in f:
      if not r.strip():continue
      try:n=json.loads(r)
      except Z5:continue
      o=str(n.get("trade_id")or"");q=str(n.get("market_id")or"")
      if o and o not in g:
       g.add(o);d.append(n)
       if q:i.add(q)
   except Z5:pass
  for e,b,h,c in((a.hz_state_file,a.hz_funnel,a.hz_open,a.hz_settled_ids),(a.b5_state_file,a.b5_funnel,a.b5_open,a.b5_settled_ids),(a.s5_state_file,a.s5_funnel,a.s5_open,a.s5_settled_ids),(a.xau_state_file,a.xau_funnel,a.xau_open,a.xau_settled_ids)):
   if e.exists():
    try:
     j=json.loads(e.read_text(encoding="utf-8"))
     for k,v in(j.get("funnel_counters")or{}).items():
      if k in b and Z0(v,int):b[k]=max(b[k],v)
     for p,l in(j.get("open_positions")or{}).items():
      if Z0(l,dict)and l.get("status")=="OPEN"and l.get("trade_id")not in c:h[str(p)]=l
    except Z5:pass
 def _read_shm_asset(self,asset):
  a=os.environ.get("PM_FAST_TICK_DIR","/dev/shm")
  if not a:return None
  p=Path(a)/f"pm_fast_tick_{asset.upper()}.json"
  if not p.exists():return None
  try:
   d=json.loads(p.read_text(encoding="utf-8"));b=float(d.get("timestamp_unix")or d.get("ts")or.0)
   if b>0 and(time.time()-b)<=5.:return d
  except Z5:pass
  return None
 def _extract_market_view(self,asset,market_id,horizon):
  b=self._read_shm_asset(asset)
  if not b:return None
  d=b.get("markets")or{};m=d.get(str(market_id));a=None
  if horizon=="5m"and Z0(b.get("m5"),dict)and str(b["m5"].get("market_id"))==str(market_id):a=b["m5"]
  elif horizon=="15m"and Z0(b.get("m15"),dict)and str(b["m15"].get("market_id"))==str(market_id):a=b["m15"]
  if m is None and a is None:return None
  c=m or a or{};return{"timestamp_unix":float(c.get("timestamp_unix")or b.get("timestamp_unix")or b.get("ts")or time.time()),"binance_spot":float(c.get("spot_price")or b.get("spot_price")or b.get("spot")or.0),"chainlink_proxy_usd_spot":float(b.get("chainlink_proxy_spot")or.0),"chainlink_twap_60s":float(b.get("chainlink_twap_60s")or.0),"authoritative_chainlink_open":float((a or{}).get("authoritative_chainlink_open")or.0),"twap_locked_mean":(a or c).get("twap_locked_mean"),"twap_locked_weight":(a or c).get("twap_locked_weight"),"coinbase_usdt_usd":float(b.get("coinbase_usdt_usd")or.0),"swissquote_bid":float(b.get("swissquote_bid")or.0),"swissquote_ask":float(b.get("swissquote_ask")or.0),"UP":c.get("UP")or{},"DOWN":c.get("DOWN")or{}}
 @staticmethod
 def _compute_signed_cushion(side,horizon,binance_spot,open_usdt,twap_open_usdt=.0,cl_usd_spot=.0,auth_cl_open_usd=.0):
  c=1. if side=="UP"else-1.;b=[]
  if binance_spot>0 and open_usdt>0:
   if horizon in("15m","5m")and twap_open_usdt>0:a=max(open_usdt,twap_open_usdt)if side=="UP"else min(open_usdt,twap_open_usdt)
   else:a=open_usdt
   b.append(c*(binance_spot-a)/a)
  if horizon in("15m","5m")and cl_usd_spot>0 and auth_cl_open_usd>0:b.append(c*(cl_usd_spot-auth_cl_open_usd)/auth_cl_open_usd)
  if not b:return None
  return min(b)
 def on_shock_signal(b,shock,historical=False):
  if historical:return False
  if b.production_mode:
   from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as l
   if not bool(l.snapshot.get("shadow_governance",{}).get("enable_hybrid_zsplit_shadow",True)):return False
  q=str(shock.get("market_id")or"")
  if not q or q in b.hz_open or q in b.hz_pending or q in b.hz_settled_markets:return False
  if len(b.hz_open)+len(b.hz_pending)>=2:return False
  J=str(shock.get("title")or"");a=J.lower();p=str(shock.get("asset")or"").upper()
  if not p:p="BTC"if("bitcoin"in a or"btc"in a)else("ETH"if("ethereum"in a or"eth"in a)else"")
  if p not in("BTC","ETH"):return False
  M=str(shock.get("horizon")or shock.get("candle_interval")or"").lower();O=str(shock.get("series_slug")or shock.get("slug")or"").lower();h=f"{M} {O} {a}"
  if re.search(r"(?<![0-9])5m(?![0-9a-z])|(?<![0-9])300s(?![0-9a-z])",h):return False
  c=False;s=re.search(r"(\d{1,2}):(\d{2})\s*(?:am|pm)?\s*-\s*(\d{1,2}):(\d{2})\s*(?:am|pm)",a)
  if s:
   Q,R=int(s.group(2)),int(s.group(4));u=(R-Q)%60
   if u==15:c=True
   elif u==5:return False
  g=bool(re.search(r"(?<![0-9])15m(?![0-9a-z])|(?<![0-9])900s(?![0-9a-z])",h))or c;N=not g and(bool(re.search(r"(?<![0-9])(?:1h|60m)(?![0-9a-z])|hourly",h))or("am et"in a or"pm et"in a))
  if not(g or N):return False
  P="15m"if g else"1h";b.hz_funnel["signals_seen"]=int(b.hz_funnel.get("signals_seen",0))+1;f=float(shock.get("t0_unix")or time.time())
  if os.environ.get("PM_DISABLE_NYSE_BLACKOUT")!="1":
   S=datetime.fromtimestamp(f,tz=timezone.utc)
   if S.hour==13 and S.minute>=30:return False
  B=float(shock.get("seconds_to_expiry")or.0)
  if P=="15m"and not((180.<=B<=390.)if b.production_mode else(90.<=B<=480.)):return False
  if P=="1h"and not((150.<=B<=2400.)if b.production_mode else(150.<=B<=6e2)):return False
  m=str(shock.get("shock_direction")or"").upper()
  if m not in("BUY","SELL"):return False
  x="UP"if m=="BUY"else"DOWN";F,_=evaluate_coinbase_venue_veto(shock,x)
  if F:return False
  y=abs(float(shock.get("shock_ofi")if shock.get("shock_ofi")is not None else 1.))
  if y<.6:return False
  H=float(shock.get("spot_at_t0")or shock.get("trigger_price")or.0);w=float(shock.get("candle_open_spot")or shock.get("finalized_1h_open")or.0);n=float(shock.get("twap_60s_open")or.0);G=float(shock.get("chainlink_proxy_usd_spot")or.0);v=float(shock.get("authoritative_chainlink_open")or.0);e=b._compute_signed_cushion(x,P,H,w,n,G,v)
  if e is None or e<4e-4:return False
  o=float(shock.get("candle_sigma")or.0);E=(o*2. if g else o)if o>.0 else(.005 if p=="BTC"else.0068);z=max(.00025,E*math.sqrt(max(B,30.)/3600.));i=e/z
  if i<.78:return False
  K=(shock.get("pre_shock_features_t0")or{}).get(x)or{};d=K.get("raw_top_asks")or[];r=K.get("raw_top_bids")or[];j=float(K.get("best_ask")or(d[0][0]if d else 1.));k=float(K.get("best_bid")or(r[0][0]if r else.0));L=float(K.get("ask_size_l1")or(d[0][1]if d else.0));A=round(j-k,4)if k>0 else.99;D=j*L;t=(.72 if g else.76)if b.production_mode else.82
  if not(.55<=j<=t)or k<=.0 or A>.03 or D<20.:return False
  b.hz_funnel["signals_evaluated"]+=1;C="TAKER_PLUS_P3A"if i>=Z_TAKER_CUT else"SHIELDED_MAKER_FIRST"
  if C=="SHIELDED_MAKER_FIRST":b.hz_funnel["maker_branch_queued"]+=1
  else:b.hz_funnel["taker_branch_queued"]+=1
  I=time.time();b.hz_pending[q]={"sleeve":"SLEEVE_HYBRID_ZSPLIT_SHADOW","trade_id":f"HZSHDW_{q}_{int(f)}_{x}","market_id":q,"title":J,"asset":p,"horizon":P,"target_token":x,"t0_unix":f,"queued_mono":I,"arrival_mono":I+b.latency_sec,"expiry_unix":float(shock.get("candle_expiry_ts")or shock.get("expiry_ts")or(f+B)),"tte_t0":B,"ask_t0":j,"bid_t0":k,"l1_usd_t0":round(D,2),"cush_t0":e,"z_strike":round(i,4),"open_usdt":w,"twap_open_usdt":n,"auth_cl_open_usd":v,"branch":C,"phase":"IN_TRANSIT","maker_px":None,"deadline_mono":None};return True
 def _ingest_btc_5m_telemetry_tick(a,d):
  r=str(d.get("asset")or"").upper();A=str(d.get("horizon")or"").lower()
  if r!="BTC"or A!="5m":return
  a.b5_funnel["ticks_scanned"]+=1;u=float(d.get("timestamp_unix")or time.time());t=float(d.get("binance_spot")or.0)
  if t>0:
   x=int(u//60)
   if x>a._btc_last_1m_bkt:
    if a._btc_last_1m_spot>0:m=max(1,x-a._btc_last_1m_bkt)if a._btc_last_1m_bkt>0 else 1;z=math.log(t/a._btc_last_1m_spot);a._btc_sigma_1h=max(.002,min(.02,math.sqrt(.94*(a._btc_sigma_1h**2)+.06*((60./m)*z*z))))
    a._btc_last_1m_spot=t;a._btc_last_1m_bkt=x
  c=str(d.get("market_id")or"")
  if not c:return
  if c in a.b5_open:a._check_open_position_exit(a.b5_open,c,d,is_btc_5m=True);return
  if c in a.b5_pending or c in a.b5_settled_markets:return
  if len(a.b5_open)+len(a.b5_pending)>=2:return
  if os.environ.get("PM_DISABLE_NYSE_BLACKOUT")!="1":
   y=datetime.fromtimestamp(u,tz=timezone.utc)
   if y.hour==13 and y.minute>=30:return
  q=float(d.get("seconds_to_expiry")or.0)
  if not(60.<=q<=180.):return
  f=float(d.get("binance_open")or.0);j=float(d.get("twap_60s_open")or.0);s=float(d.get("chainlink_proxy_usd_spot")or.0);g=float(d.get("authoritative_chainlink_open")or.0)
  if t<=0 or f<=0:return
  h=max(.00025,a._btc_sigma_1h*math.sqrt(max(q,15.)/3600.))
  for k in("UP","DOWN"):
   v=d.get(k)or{};p=float(v.get("best_bid")or.0);l=float(v.get("best_ask")or 1.);w=float(v.get("ask_size_l1")or.0)
   if v.get("is_crossed")or p<=.0 or l>=.99 or p>=l:continue
   o=round(l-p,4);i=l*w
   if not(.55<=l<=.85)or o>.03 or i<15.:continue
   b=a._compute_signed_cushion(k,"5m",t,f,j,s,g)
   if b is None or b<3e-4:continue
   e=b/h
   if e<.8:continue
   n=time.time();a.b5_funnel["candidates_queued"]+=1;a.b5_pending[c]={"sleeve":"SLEEVE_BTC_5M_SNIPER_SHADOW","trade_id":f"BTC5M_{c}_{int(u)}_{k}","market_id":c,"title":str(d.get("title")or f"BTC 5m {c}"),"asset":"BTC","horizon":"5m","target_token":k,"t0_unix":u,"queued_mono":n,"arrival_mono":n+a.latency_sec,"expiry_unix":u+q,"tte_t0":q,"ask_t0":l,"bid_t0":p,"l1_usd_t0":round(i,2),"cush_t0":b,"z_strike":round(e,4),"open_usdt":f,"twap_open_usdt":j,"auth_cl_open_usd":g,"latest_tick":d};break
 def _ingest_sol_5m_telemetry_tick(a,d):
  t=str(d.get("asset")or"").upper();C=str(d.get("horizon")or"").lower()
  if t!="SOL"or C!="5m":return
  a.s5_funnel["ticks_scanned"]+=1;w=float(d.get("timestamp_unix")or time.time());v=float(d.get("binance_spot")or.0)
  if v>0:
   z=int(w//60)
   if z>a._sol_last_1m_bkt:
    if a._sol_last_1m_spot>0:n=max(1,z-a._sol_last_1m_bkt)if a._sol_last_1m_bkt>0 else 1;B=math.log(v/a._sol_last_1m_spot);a._sol_sigma_1h=max(.004,min(.03,math.sqrt(.94*(a._sol_sigma_1h**2)+.06*((60./n)*B*B))))
    a._sol_last_1m_spot=v;a._sol_last_1m_bkt=z
  c=str(d.get("market_id")or"")
  if not c:return
  if c in a.s5_open:a._check_open_position_exit(a.s5_open,c,d,sleeve_tag="s5");return
  if c in a.s5_pending or c in a.s5_settled_markets:return
  if len(a.s5_open)+len(a.s5_pending)>=2:return
  if os.environ.get("PM_DISABLE_NYSE_BLACKOUT")!="1":
   A=datetime.fromtimestamp(w,tz=timezone.utc)
   if A.hour==13 and A.minute>=30:return
  s=float(d.get("seconds_to_expiry")or.0)
  if not(60.<=s<=180.):return
  g=float(d.get("binance_open")or.0);k=float(d.get("twap_60s_open")or.0);u=float(d.get("chainlink_proxy_usd_spot")or.0);h=float(d.get("authoritative_chainlink_open")or.0)
  if v<=0 or g<=0:return
  e=float(d.get("candle_sigma")or.0);p=(e*math.sqrt(12.))if e>.0 else a._sol_sigma_1h;i=max(.00035,p*math.sqrt(max(s,15.)/3600.))
  for l in("UP","DOWN"):
   x=d.get(l)or{};r=float(x.get("best_bid")or.0);m=float(x.get("best_ask")or 1.);y=float(x.get("ask_size_l1")or.0)
   if x.get("is_crossed")or r<=.0 or m>=.99 or r>=m:continue
   q=round(m-r,4);j=m*y
   if not(.55<=m<=.85)or q>.03 or j<15.:continue
   b=a._compute_signed_cushion(l,"5m",v,g,k,u,h)
   if b is None or b<4e-4:continue
   f=b/i
   if f<.8:continue
   o=time.time();a.s5_funnel["candidates_queued"]+=1;a.s5_pending[c]={"sleeve":"SLEEVE_SOL_5M_CANARY_SHADOW","trade_id":f"SOL5M_{c}_{int(w)}_{l}","market_id":c,"title":str(d.get("title")or f"SOL 5m {c}"),"asset":"SOL","horizon":"5m","target_token":l,"t0_unix":w,"queued_mono":o,"arrival_mono":o+a.latency_sec,"expiry_unix":w+s,"tte_t0":s,"ask_t0":m,"bid_t0":r,"l1_usd_t0":round(j,2),"cush_t0":b,"z_strike":round(f,4),"open_usdt":g,"twap_open_usdt":k,"auth_cl_open_usd":h,"latest_tick":d};break
 def ingest_xau_15m_tick(a,d):
  y=str(d.get("asset")or"").upper();H=str(d.get("horizon")or"").lower()
  if y not in("XAU","GOLD")or H!="15m":return False
  a.xau_funnel["ticks_scanned"]+=1;C=float(d.get("timestamp_unix")or time.time());s,_=is_xau_cme_blackout_or_inactive_session(C)
  if s:a.xau_funnel["cme_or_session_blocked"]+=1;return False
  p=compute_synthetic_xau_usd_anchor(binance_xau_usdt=float(d.get("binance_xau_usdt")or d.get("binance_spot")or.0),coinbase_usdt_usd=float(d.get("coinbase_usdt_usd")or.0),swissquote_bid=float(d.get("swissquote_bid")or.0),swissquote_ask=float(d.get("swissquote_ask")or.0),max_basis_bps=2.5)
  if not p["valid"]:a.xau_funnel["basis_or_anchor_rejected"]+=1;return False
  e=float(p["xau_usd"]);F=int(C//60)
  if F>a._xau_last_1m_bkt:
   if a._xau_last_1m_spot>0:t=max(1,F-a._xau_last_1m_bkt)if a._xau_last_1m_bkt>0 else 1;G=math.log(e/a._xau_last_1m_spot);a._xau_sigma_1h=max(.001,min(.012,math.sqrt(.94*(a._xau_sigma_1h**2)+.06*((60./t)*G*G))))
   a._xau_last_1m_spot=e;a._xau_last_1m_bkt=F
  f=str(d.get("market_id")or"")
  if not f:return False
  if f in a.xau_open:z=dict(d,chainlink_proxy_usd_spot=e);a._check_open_position_exit(a.xau_open,f,z,sleeve_tag="xau");return False
  if f in a.xau_pending or f in a.xau_settled_markets:return False
  if len(a.xau_open)+len(a.xau_pending)>=1:return False
  x=float(d.get("seconds_to_expiry")or.0)
  if not(90.<=x<=480.):return False
  n=d.get("authoritative_chainlink_open")or d.get("strike_usd")
  if n is None or float(n)<=.0:a.xau_funnel["basis_or_anchor_rejected"]+=1;return False
  c=round(float(n),3);i=float(d.get("candle_sigma")or.0);w=(i*2.)if i>.0 else a._xau_sigma_1h;l=max(.00018,w*math.sqrt(x/3600.))
  for j in("UP","DOWN"):
   B=d.get(j)or{};v=d.get("DOWN"if j=="UP"else"UP")or{};o=float(B.get("best_bid")or.0);k=float(B.get("best_ask")or 1.);D=float(B.get("ask_size_l1")or.0);E=float(B.get("bid_size_l1")or.0);h=float(v.get("best_bid")or.0)
   if B.get("is_crossed")or o<=.0 or k>=.99 or o>=k:continue
   r=round(k-o,4);q=k*D
   if not(.56<=k<=.83)or r>.02 or q<50.:continue
   A=1. if j=="UP"else-1.;u=A*(e-c)/c
   if u<.00025:continue
   g=u/l
   if g<.85:continue
   b=round(min(.82,k-.01,o+(.01 if r>=.02 else.0)),2)
   if b<.55 or b>=k-1e-6:continue
   if b<=o+1e-6 and(o*E)>MAX_MAKER_JOIN_QUEUE_USD:a.xau_funnel["queue_depth_rejected"]+=1;continue
   if h>.0 and round(1.-h,4)<=b+1e-6:a.xau_funnel["shield_or_comp_canceled"]+=1;continue
   m=time.time();a.xau_funnel["maker_queued"]+=1;a.xau_pending[f]={"sleeve":"SLEEVE_XAU_15M_MAKER_SHADOW","trade_id":f"XAU15M_{f}_{int(C)}_{j}","market_id":f,"title":str(d.get("title")or f"XAU/USD 15m {f}"),"asset":"XAU","horizon":"15m","target_token":j,"t0_unix":C,"queued_mono":m,"arrival_mono":m+a.latency_sec,"expiry_unix":C+x,"tte_t0":x,"ask_t0":k,"bid_t0":o,"maker_px":b,"deadline_mono":m+a.latency_sec+MAKER_TTL_SEC,"l1_usd_t0":round(q,2),"cush_t0":u,"z_strike":round(g,4),"open_usdt":.0,"twap_open_usdt":.0,"auth_cl_open_usd":c,"latest_tick":d};return True
  return False
 def _step_hz_pending(b,now_u):
  for d,p in list(b.hz_pending.items()):
   if now_u<p["arrival_mono"]:continue
   k=b._extract_market_view(p["asset"],d,p["horizon"])
   if k is None:
    if now_u>p["arrival_mono"]+MAKER_TTL_SEC+2.:b.hz_pending.pop(d,None)
    continue
   u=p["target_token"];r="DOWN"if u=="UP"else"UP";w=k.get(u)or{};v=k.get(r)or{};e=w.get("raw_top_asks")or[];f=w.get("raw_top_bids")or[];c=float(w.get("best_ask")or(e[0][0]if e else 1.));h=float(w.get("best_bid")or(f[0][0]if f else.0));s=float(w.get("ask_size_l1")or(e[0][1]if e else.0));t=float(w.get("bid_size_l1")or(f[0][1]if f else.0));i=float(v.get("best_bid")or.0);n=c*s;j=b._compute_signed_cushion(u,p["horizon"],float(k.get("binance_spot")or.0),p["open_usdt"],p["twap_open_usdt"],float(k.get("chainlink_proxy_usd_spot")or.0),p["auth_cl_open_usd"])
   if j is not None and(j<=.0 or j<p["cush_t0"]*(1.-SHIELD_DECAY_FRAC)):b.hz_funnel["shield_canceled"]+=1;b.hz_pending.pop(d,None);continue
   if p["phase"]=="IN_TRANSIT":
    if(p["ask_t0"]-c)>=.04:b.hz_funnel["post_only_or_collapse_rejected"]+=1;b.hz_pending.pop(d,None);continue
    if p["branch"]=="TAKER_PLUS_P3A":
     q=min(.81,round(p["ask_t0"]+.02,4))
     if.0<c<=q and n>=SHADOW_ELASTIC_USD:m=SHADOW_TICKET_USD if n>=SHADOW_TICKET_USD else SHADOW_ELASTIC_USD;g="STEP1_SMART_FAK"if m>=SHADOW_TICKET_USD else"STEP2_ELASTIC_DOWNSNAP";b.hz_funnel["taker_fak_filled"]+=1;b._open_shadow_position(b.hz_open,p,c,m,is_maker=False,step_tag=g,entry_ts=float(k.get("timestamp_unix")or now_u));b.hz_pending.pop(d,None);continue
     p["branch_step_tag"]="STEP4_PHASE3A_MAKER_RESCUE"
    else:p["branch_step_tag"]="SHIELDED_MAKER_FIRST"
    o=h if h>.0 else max(.01,c-.02);a=round(min(.82,c-.01,max(o,p["ask_t0"]-.01)),2)
    if a<.55 or a>=c-1e-6:b.hz_funnel["post_only_or_collapse_rejected"]+=1;b.hz_pending.pop(d,None);continue
    if a<=h+1e-6 and(h*t)>MAX_MAKER_JOIN_QUEUE_USD:b.hz_funnel["queue_depth_rejected"]+=1;b.hz_pending.pop(d,None);continue
    if i>.0 and round(1.-i,4)<=a+1e-6:b.hz_funnel["complement_shield_canceled"]+=1;b.hz_pending.pop(d,None);continue
    p["phase"]="RESTING_MAKER";p["maker_px"]=a;p["deadline_mono"]=now_u+MAKER_TTL_SEC;continue
   a=float(p["maker_px"])
   if i>.0:
    l=round(1.-i,4)
    if l<=a-1e-6 or(c>a+1e-6 and l<=a+1e-6):b.hz_funnel["complement_shield_canceled"]+=1;b.hz_pending.pop(d,None);continue
   if.0<c<=a:
    g=str(p.get("branch_step_tag")or"SHIELDED_MAKER_FIRST")
    if g=="STEP4_PHASE3A_MAKER_RESCUE":b.hz_funnel["phase3a_rescue_filled"]+=1
    else:b.hz_funnel["maker_filled"]+=1
    b._open_shadow_position(b.hz_open,p,a,SHADOW_TICKET_USD,is_maker=True,step_tag=g,entry_ts=float(k.get("timestamp_unix")or now_u));b.hz_pending.pop(d,None)
   elif now_u>=float(p["deadline_mono"]or.0):b.hz_funnel["ttl_expired_unfilled"]+=1;b.hz_pending.pop(d,None)
 def _step_b5_pending(a,now_u):a._step_5m_sniper_pending("BTC",a.b5_pending,a.b5_open,a.b5_funnel,"BTC5M_TAKER_FAK",now_u)
 def _step_s5_pending(a,now_u):a._step_5m_sniper_pending("SOL",a.s5_pending,a.s5_open,a.s5_funnel,"SOL5M_TAKER_FAK",now_u)
 def _step_5m_sniper_pending(h,asset_sym,pending_map,open_map,funnel_map,step_tag,now_u):
  for g,p in list(pending_map.items()):
   if now_u<p["arrival_mono"]:continue
   d=h._extract_market_view(asset_sym,g,"5m")
   if d is None:
    l=p.get("latest_tick")or{}
    if float(l.get("timestamp_unix")or.0)>=p["t0_unix"]+.35:d=l
    elif now_u>p["arrival_mono"]+2.5:funnel_map["transit_swept_or_shielded"]+=1;pending_map.pop(g,None);continue
    else:continue
   j=p["target_token"];k=d.get(j)or{};a=k.get("raw_top_asks")or[];b=float(k.get("best_ask")or(a[0][0]if a else 1.));f=float(k.get("ask_size_l1")or(a[0][1]if a else.0));i=b*f;c=h._compute_signed_cushion(j,"5m",float(d.get("binance_spot")or.0),p["open_usdt"],p["twap_open_usdt"],float(d.get("chainlink_proxy_usd_spot")or.0),p["auth_cl_open_usd"]);e=min(.85,round(p["ask_t0"]+.02,4))
   if(c is not None and c>.0 and.0<b<=e and(p["ask_t0"]-b)<.04 and i>=SHADOW_ELASTIC_USD):funnel_map["taker_filled"]+=1;h._open_shadow_position(open_map,p,b,SHADOW_TICKET_USD,is_maker=False,step_tag=step_tag,entry_ts=float(d.get("timestamp_unix")or now_u))
   else:funnel_map["transit_swept_or_shielded"]+=1
   pending_map.pop(g,None)
 def _step_xau_pending(a,now_u):
  for d,p in list(a.xau_pending.items()):
   if now_u<p["arrival_mono"]:continue
   c=a._extract_market_view("XAU",d,"15m")
   if c is None:
    n=p.get("latest_tick")or{}
    if float(n.get("timestamp_unix")or.0)>=p["t0_unix"]+.1:c=n
    elif now_u>float(p.get("deadline_mono")or(p["arrival_mono"]+MAKER_TTL_SEC)):a.xau_funnel["ttl_expired_unfilled"]+=1;a.xau_pending.pop(d,None);continue
    else:continue
   i=compute_synthetic_xau_usd_anchor(binance_xau_usdt=float(c.get("binance_xau_usdt")or c.get("binance_spot")or.0),coinbase_usdt_usd=float(c.get("coinbase_usdt_usd")or.0),swissquote_bid=float(c.get("swissquote_bid")or.0),swissquote_ask=float(c.get("swissquote_ask")or.0),max_basis_bps=2.5)
   if not i["valid"]:a.xau_funnel["shield_or_comp_canceled"]+=1;a.xau_pending.pop(d,None);continue
   j=float(i["xau_usd"]);k=p["target_token"];m=1. if k=="UP"else-1.;f=m*(j-float(p["auth_cl_open_usd"]))/float(p["auth_cl_open_usd"])
   if f<=.0 or f<p["cush_t0"]*(1.-SHIELD_DECAY_FRAC):a.xau_funnel["shield_or_comp_canceled"]+=1;a.xau_pending.pop(d,None);continue
   o=c.get(k)or{};l=c.get("DOWN"if k=="UP"else"UP")or{};g=float(o.get("best_ask")or 1.);h=float(l.get("best_bid")or.0);b=float(p["maker_px"])
   if h>.0:
    e=round(1.-h,4)
    if e<=b-1e-6 or(g>b+1e-6 and e<=b+1e-6):a.xau_funnel["shield_or_comp_canceled"]+=1;a.xau_pending.pop(d,None);continue
   if.0<g<=b:a.xau_funnel["maker_filled"]+=1;a._open_shadow_position(a.xau_open,p,b,XAU_TICKET_USD,is_maker=True,step_tag="XAU_SHIELDED_MAKER_FIRST",entry_ts=float(c.get("timestamp_unix")or now_u));a.xau_pending.pop(d,None)
   elif now_u>=float(p.get("deadline_mono")or.0):a.xau_funnel["ttl_expired_unfilled"]+=1;a.xau_pending.pop(d,None)
 def _open_shadow_position(self,open_map,p,fill_px,notional_usd,is_maker,step_tag,entry_ts=None):
  d=round(notional_usd/fill_px,4);c=str(p.get("asset")or"").upper()in("XAU","GOLD","XAG")
  if is_maker:b=.0;a=.0 if c else _maker_rebate_20pct_usd(d,fill_px)
  else:_,b=calculate_taker_fee(notional_usd,fill_px,fee_rate=.07,fee_exponent=1.);a=.0
  e=float(entry_ts)if entry_ts is not None else time.time();open_map[p["market_id"]]={"sleeve":p["sleeve"],"trade_id":p["trade_id"],"market_id":p["market_id"],"title":p["title"],"asset":p["asset"],"horizon":p["horizon"],"target_token":p["target_token"],"branch":p.get("branch",step_tag),"entry_step":step_tag,"is_maker_entry":is_maker,"entry_time":_utc_now_str(),"entry_unix":e,"t0_unix":p["t0_unix"],"expiry_unix":p["expiry_unix"],"tte_at_t0":round(p["tte_t0"],1),"z_strike":p["z_strike"],"cush_t0_pct":round(p["cush_t0"]*1e2,4),"open_usdt":p["open_usdt"],"twap_open_usdt":p["twap_open_usdt"],"auth_cl_open_usd":p["auth_cl_open_usd"],"entry_price":round(fill_px,4),"shares_bought":d,"notional_usd":round(notional_usd,2),"taker_fee_usd":round(b,4),"maker_rebate_20pct_est_usd":a,"take_profit_maker_limit_px":.98,"status":"OPEN"};self.save_states()
 def _check_open_position_exit(r,open_map,m_id,view,is_btc_5m=False,sleeve_tag=None):
  a=open_map.get(m_id)
  if not a or a.get("status")!="OPEN":return
  q=sleeve_tag or("b5"if is_btc_5m else"hz");j=float(view.get("timestamp_unix")or time.time());w=j-float(a.get("entry_unix")or.0);c=float(view.get("seconds_to_expiry")or max(.0,float(a["expiry_unix"])-j));x=a["target_token"];C=view.get(x)or{};h=C.get("raw_top_bids")or[];n=C.get("raw_top_asks")or[];b=float(C.get("best_bid")or(h[0][0]if h else.0));p=float(C.get("best_ask")or(n[0][0]if n else 1.));t=(not C.get("is_crossed"))and((.01<=b<p<=.999)or(b>=.98 and p>b));i=float(a.get("take_profit_maker_limit_px")or.98);d=str(a.get("asset")or"").upper()in("XAU","GOLD","XAG")
  if w>=4. and c>=15. and t and b>=i and(b>=i+.01 or p>i):k=round(a["shares_bought"]*i,4);v=.0 if d else _maker_rebate_20pct_usd(a["shares_bought"],i);r._finalize_closed_trade(pos=a,exit_px=i,payout_usd=k,exit_fee_usd=.0,exit_rebate_est_usd=v,exit_reason="MAKER_TP_98_FILLED",sleeve_tag=q);open_map.pop(m_id,None);return
  if c>=25. and b>=.12:
   if not d and.0<c<60. and a.get("horizon")in("15m","5m"):
    s=float(view.get("chainlink_proxy_usd_spot")or view.get("binance_spot")or.0);z=float(a.get("auth_cl_open_usd")or a.get("open_usdt")or.0);A=(r._sol_sigma_1h if a.get("asset")=="SOL"else(r._btc_sigma_1h if a.get("asset")=="BTC"else.0068));B,_=should_suppress_final60s_twap_salvage(side=x,strike_open=z,current_spot=s,twap_locked_mean=view.get("twap_locked_mean"),tte_sec=c,sigma_1h=A,twap_locked_weight=view.get("twap_locked_weight"))
    if B:a.pop("wrong_side_start_ts",None);return
   g=r._compute_signed_cushion(x,a["horizon"],float(view.get("binance_spot")or.0),a["open_usdt"],a["twap_open_usdt"],float(view.get("chainlink_proxy_usd_spot")or.0),a["auth_cl_open_usd"])
   if g is not None:
    if g>=.0:a.pop("wrong_side_start_ts",None)
    else:
     if c>9e2:u,e,m=.0014,.0011,22.
     elif c>180.:u,e,m=.0011,9e-4,18.
     else:u,e,m=9e-4,.00075,10.
     l=-g;o=a.get("wrong_side_start_ts")
     if o is None:
      if l>=u:a["wrong_side_start_ts"]=j
     elif l>=e:
      if(j-float(o))>=m:f=min(b,_walk_bids_vwap(h,a["shares_bought"],b));f=max(.01,f);k=round(a["shares_bought"]*f,4);y=.0 if d else calculate_taker_fee(k,f,fee_rate=.07,fee_exponent=1.)[1];r._finalize_closed_trade(pos=a,exit_px=f,payout_usd=k,exit_fee_usd=y,exit_rebate_est_usd=.0,exit_reason="SALVAGE_SPOT_ONLY_3ZONE",sleeve_tag=q);open_map.pop(m_id,None)
     else:a.pop("wrong_side_start_ts",None)
 def on_telemetry_tick(a,m_id,telem):
  if m_id in a.hz_open:a._check_open_position_exit(a.hz_open,m_id,telem,sleeve_tag="hz")
  if m_id in a.b5_open:a._check_open_position_exit(a.b5_open,m_id,telem,sleeve_tag="b5")
  if m_id in a.s5_open:a._check_open_position_exit(a.s5_open,m_id,telem,sleeve_tag="s5")
  if m_id in a.xau_open:a._check_open_position_exit(a.xau_open,m_id,telem,sleeve_tag="xau")
 def on_market_resolution(b,m_id,resolution):
  a=str(resolution.get("gamma_winning_outcome")or resolution.get("winning_outcome")or resolution.get("winner")or"").upper()
  if a not in("UP","DOWN"):return
  f=str(m_id)
  for d,h in((b.hz_open,"hz"),(b.b5_open,"b5"),(b.s5_open,"s5"),(b.xau_open,"xau")):
   c=d.pop(f,None)
   if not c or c.get("status")!="OPEN":continue
   g=(c["target_token"]==a);e=round(c["shares_bought"]*1.,4)if g else.0;c["oracle_mismatch"]=bool(resolution.get("oracle_mismatch",False));c["winning_outcome"]=a;b._finalize_closed_trade(pos=c,exit_px=1. if g else.0,payout_usd=e,exit_fee_usd=.0,exit_rebate_est_usd=.0,exit_reason="RESOLVED_WIN"if g else"RESOLVED_LOSS_WIPEOUT",sleeve_tag=h)
 def _finalize_closed_trade(a,pos,exit_px,payout_usd,exit_fee_usd,exit_rebate_est_usd,exit_reason,is_btc_5m=False,sleeve_tag=None):
  g=sleeve_tag or("b5"if is_btc_5m else"hz");b=round(payout_usd-pos["notional_usd"]-pos["taker_fee_usd"]-exit_fee_usd,2);j=round(float(pos.get("maker_rebate_20pct_est_usd")or.0)+exit_rebate_est_usd,4);pos.update({"status":"CLOSED","exit_reason":exit_reason,"exit_price":round(exit_px,4),"exit_fee_usd":round(exit_fee_usd,4),"payout_usd":round(payout_usd,2),"net_pnl_usd":b,"net_pnl_with_20pct_rebate_usd":round(b+j,2),"won":bool(b>0),"settle_time":_utc_now_str()});i={"hz":(a.hz_settled_ids,a.hz_settled_markets,a.hz_trades,a.hz_ledger_file),"b5":(a.b5_settled_ids,a.b5_settled_markets,a.b5_trades,a.b5_ledger_file),"s5":(a.s5_settled_ids,a.s5_settled_markets,a.s5_trades,a.s5_ledger_file),"xau":(a.xau_settled_ids,a.xau_settled_markets,a.xau_trades,a.xau_ledger_file)};e,h,d,c=i[g]
  if pos["trade_id"]in e:return
  e.add(pos["trade_id"]);h.add(pos["market_id"]);d.append(pos)
  with open(c,"a",encoding="utf-8")as f:f.write(json.dumps(pos)+"\n")
  a.save_states()
 def _tail_jsonl_file(e,path,pos_attr):
  if not path.exists():return[]
  g=[]
  try:
   b=path.stat().st_size;a=getattr(e,pos_attr)
   if b<a:setattr(e,pos_attr,b);a=b
   if b>a:
    with open(path,"rb")as f:f.seek(a);d=f.read()
    c=d.rfind(b"\n")+1
    if c>0:
     setattr(e,pos_attr,a+c)
     for h in d[:c].decode("utf-8",errors="ignore").splitlines():
      if h.strip():
       try:g.append(json.loads(h))
       except Z5:pass
  except Z5:pass
  return g
 def poll_tick(a,shutdown_requested=False):
  if shutdown_requested:a.save_states();return
  n=time.time();c={}
  if a.production_mode:from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as i;c=i.snapshot.get("shadow_governance",{})or{}
  l=bool(c.get("enable_btc_5m_sniper_shadow",c.get("enable_btc_5m_shadow",False)));m=bool(c.get("enable_sol_5m_canary_shadow",c.get("enable_sol_5m_shadow",False)))
  if(not a.production_mode)or l:
   for f in a._tail_jsonl_file(a.b5_telem_file,"b5_file_pos"):
    a._ingest_btc_5m_telemetry_tick(f);b=str(f.get("market_id")or"")
    if b in a.b5_pending:a.b5_pending[b]["latest_tick"]=f
  if(not a.production_mode)or m:
   for f in a._tail_jsonl_file(a.s5_telem_file,"s5_file_pos"):
    a._ingest_sol_5m_telemetry_tick(f);b=str(f.get("market_id")or"")
    if b in a.s5_pending:a.s5_pending[b]["latest_tick"]=f
  if(not a.production_mode)or bool(c.get("enable_xau_15m_maker_shadow",True)):
   for f in a._tail_jsonl_file(a.xau_telem_file,"xau_file_pos"):
    a.ingest_xau_15m_tick(f);b=str(f.get("market_id")or"")
    if b in a.xau_pending:a.xau_pending[b]["latest_tick"]=f
  d=((a.t15_btc_file,"t15_btc_pos"),(a.t15_eth_file,"t15_eth_pos"),(a.t1h_btc_file,"t1h_btc_pos"),(a.t1h_eth_file,"t1h_eth_pos"))
  if a.hz_open:
   for h,j in d:
    for f in a._tail_jsonl_file(h,j):
     b=str(f.get("market_id")or"")
     if b in a.hz_open:a._check_open_position_exit(a.hz_open,b,f,sleeve_tag="hz")
  else:
   for h,j in d:
    if h.exists():setattr(a,j,h.stat().st_size)
  g=time.time()
  if a.hz_pending:a._step_hz_pending(g)
  if a.b5_pending:a._step_b5_pending(g)
  if a.s5_pending:a._step_s5_pending(g)
  if a.xau_pending:a._step_xau_pending(g)
  for b,k in list(a.hz_open.items()):
   e=a._extract_market_view(k["asset"],b,k["horizon"])
   if e is not None:a._check_open_position_exit(a.hz_open,b,e,sleeve_tag="hz")
  for b,k in list(a.b5_open.items()):
   e=a._extract_market_view("BTC",b,"5m")
   if e is not None:a._check_open_position_exit(a.b5_open,b,e,sleeve_tag="b5")
  for b,k in list(a.s5_open.items()):
   e=a._extract_market_view("SOL",b,"5m")
   if e is not None:a._check_open_position_exit(a.s5_open,b,e,sleeve_tag="s5")
  for b,k in list(a.xau_open.items()):
   e=a._extract_market_view("XAU",b,"15m")
   if e is not None:a._check_open_position_exit(a.xau_open,b,e,sleeve_tag="xau")
  if(n-a._last_state_flush_ts)>=15.:a.save_states()
 def _build_sleeve_state(self,sleeve_id,strategy_desc,min_grad_trades,trades,open_map,pending_map,funnel,ledger_path,ticket_usd=SHADOW_TICKET_USD):n=len(trades);b=[float(t.get("net_pnl_usd")or.0)for t in trades];c=[float(t.get("net_pnl_with_20pct_rebate_usd")or t.get("net_pnl_usd")or.0)for t in trades];e=sum(1 for x in b if x>0);l=round((e/n)*1e2,2)if n>0 else.0;j=sum(x for x in b if x>0);i=abs(sum(x for x in b if x<=0));k=round(j/i,3)if i>1e-6 else(99. if j>0 else.0);a=round(sum(b),2);h=round(sum(float(t.get("taker_fee_usd")or.0)+float(t.get("exit_fee_usd")or.0)for t in trades),2);d,f=_bootstrap_prob_positive(b);g=bool(n>=min_grad_trades and k>=1.5 and f[0]>.0 and d>=.95);return{"timestamp":_utc_now_str(),"sleeve_id":sleeve_id,"strategy":strategy_desc,"graduation_criteria":f"trades >= {min_grad_trades}, PF >= 1.50, bootstrap_95ci_lo > $0.00 (P(>0) >= 95%)","ready_for_live_graduation":g,"initial_capital":SHADOW_INITIAL_CAPITAL,"ticket_notional_usd":ticket_usd,"current_equity":round(SHADOW_INITIAL_CAPITAL+a,2),"realized_pnl":a,"realized_pnl_with_20pct_maker_rebate":round(sum(c),2),"profit_factor":k,"win_rate_pct":l,"bootstrap_prob_positive":d,"bootstrap_95ci_total_pnl":f,"total_fees_paid":h,"total_trades_settled":n,"winning_trades":e,"losing_trades":n-e,"active_open_positions_count":len(open_map),"open_positions":dict(open_map),"pending_orders_count":len(pending_map),"funnel_counters":dict(funnel),"status":"RUNNING","ledger_file":str(ledger_path)}
 def save_states(a):
  a._last_state_flush_ts=time.time();e=a._build_sleeve_state(sleeve_id="SLEEVE_HYBRID_ZSPLIT_SHADOW",strategy_desc="BTC/ETH 15m+1h Hybrid z-Split (0.78<=z<1.20 Shielded Maker 0% Fee + Comp-Book Shield + <=45$ Queue Cap, z>=1.20 Taker+P3A)",min_grad_trades=50,trades=a.hz_trades,open_map=a.hz_open,pending_map=a.hz_pending,funnel=a.hz_funnel,ledger_path=a.hz_ledger_file);d=a._build_sleeve_state(sleeve_id="SLEEVE_BTC_5M_SNIPER_SHADOW",strategy_desc="BTC-Only 5m Final-TWAP Sniper (TTE 60-180s, USD Chainlink + USDT Dual-Strike Cush>=3bps, z>=0.80, px<=0.85, ETH/SOL Excluded)",min_grad_trades=60,trades=a.b5_trades,open_map=a.b5_open,pending_map=a.b5_pending,funnel=a.b5_funnel,ledger_path=a.b5_ledger_file);g=a._build_sleeve_state(sleeve_id="SLEEVE_SOL_5M_CANARY_SHADOW",strategy_desc="SOL-Only 5m Isolated Canary Shadow (TTE 60-180s, sqrt(12) vol, Dual-Strike Cush>=4bps, z>=0.80, px<=0.85)",min_grad_trades=60,trades=a.s5_trades,open_map=a.s5_open,pending_map=a.s5_pending,funnel=a.s5_funnel,ledger_path=a.s5_ledger_file);c=a._build_sleeve_state(sleeve_id="SLEEVE_XAU_15M_MAKER_SHADOW",strategy_desc="XAU/USD 15m Shielded Maker-First (3-dec synth USD + Swissquote <=2.5bps, single-spot diffusion, CME/Session gated, 0% fee/0% rebate, $12 clip)",min_grad_trades=40,trades=a.xau_trades,open_map=a.xau_open,pending_map=a.xau_pending,funnel=a.xau_funnel,ledger_path=a.xau_ledger_file,ticket_usd=XAU_TICKET_USD)
  for h,b in((e,a.hz_state_file),(d,a.b5_state_file),(g,a.s5_state_file),(c,a.xau_state_file)):
   i=b.with_suffix(f".tmp.{os.getpid()}")
   try:
    with open(i,"w",encoding="utf-8")as f:json.dump(h,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(i,b)
   except Z5:
    if i.exists():
     try:i.unlink()
     except Z5:pass
# ======================================================================================
# [03/16] MODULE: src/polymarket_research/orderflow_wfo_simulators.py
# PURPOSE: v4.0 100ms Micro-Clip 4-Step Cascade Replay, D1 Latency-Skew WFO & Legging-Drag Parity Engine
# ======================================================================================

Z0=isinstance
import json;import math;from pathlib import Path;DEFAULT_FEE_RATE=.07
def v2_taker_fee_per_share(px,fee_rate=DEFAULT_FEE_RATE,fee_exponent=1.):
 if fee_rate<=.0:return.0
 a=max(.001,min(.999,float(px)));return float(fee_rate)*((a*(1.-a))**float(fee_exponent))
def build_candidate_micro_clips(cand):
 g=cand.get("micro_clips")
 if Z0(g,(list,tuple))and g:
  j=[(float(r[0]),float(r[1]),float(r[2]),float(r[3]))for r in g if Z0(r,(list,tuple))and len(r)>=4 and float(r[0])>.0]
  if j:j.sort(key=lambda x:x[0]);return j
 c=float(cand.get("cushion_oracle",cand.get("cushion_min",.0))or.0);e=float(cand.get("bid_t0",.0)or.0);d=float(cand.get("ask_t0",1.)or 1.);b=float(cand.get("ask_500ms")or d);f=float(cand.get("ask_1000ms")or b);k=float(cand.get("tte",3e2)or 3e2);a=[(.1,c,e,round(.5*(d+b),4)),(.25,c,e,round(.25*d+.75*b,4)),(.5,c,max(.01,round(b-max(.01,d-e),4)),b),(1.,c,max(.01,round(f-max(.01,d-e),4)),f)]
 for h in cand.get("path")or():
  if len(h)<4:continue
  i=round(max(.0,k-float(h[0])),3)
  if 1.05<=i<=6.:a.append((i,float(h[1]),float(h[2]),float(h[3])))
 a.sort(key=lambda x:x[0]);return a
def _clip_at_or_after(clips,target_dt,fallback):
 for a in clips:
  if a[0]>=target_dt-1e-6:return a
 return clips[-1]if clips else fallback
def simulate_microclip_cascade_entry(cand,cfg,latency_mode="500ms"):
 j=float(cand.get("ask_t0",1.)or 1.);af=float(cand.get("bid_t0",.0)or.0);ah=float(cfg.get("min_px",.52));l=float(cfg.get("max_px",.85));V=float(cfg.get("fak_buffer",.02));s=float(cfg.get("fee_rate",DEFAULT_FEE_RATE));b=max(5.,float(cfg.get("cascade_ticket_usd",16.5)));g=max(5.,min(b,float(cfg.get("elastic_downsnap_usd",12.))));G=float(cfg.get("fallback_2c_min_z",1.25));N=float(cfg.get("fallback_2c_add",.02));E=bool(cfg.get("enable_elastic_downsnap",True));M=bool(cfg.get("enable_fallback_2c",True));F=bool(cfg.get("enable_phase3a_rescue",True));I=max(.2,float(cfg.get("phase3a_ttl_s",3.5)));w=min(.95,max(.1,float(cfg.get("phase3a_spot_shield_decay",.5))));n=float(cand.get("cushion_oracle",cand.get("cushion_min",.0))if cfg.get("use_cl_proxy",True)else cand.get("cushion_min",.0));am=float(cand.get("z_oracle",cand.get("z_cushion",.0))if cfg.get("use_cl_proxy",True)else cand.get("z_cushion",.0));f=float(cand.get("l1_ask_usd",b)or.0);T=max(.0,float(cand.get("slip20_t0",.0)or.0));ae=float(cand.get("shock_vol",.0)or.0);U=build_candidate_micro_clips(cand);C=.5 if latency_mode=="500ms"else 1.;q=float(cand.get("ask_500ms"if latency_mode=="500ms"else"ask_1000ms")or j);t=_clip_at_or_after(U,C,(C,n,af,q));K=q if cand.get("micro_clips")is None else float(t[3]);Q=float(t[1]);L=float(t[2])if float(t[2])>.0 else max(.01,round(K-max(.01,j-af),4))
 if(j-K)>=.04:return None
 m=.01 if(ae>=4.5e5 and f<b*1.5)else.0;e=round(min(.99,K+m),4);c=round(min(l,j+V),4);H=bool(cfg.get("hybrid_z_split",False));R=float(cfg.get("z_taker_cut",1.2));a=H and am<R
 if not a:
  if.0<e<.99 and f>=b:
   p=round(max(e,j+min(.03,T)),4)
   if p<=c and p<=l:return(p,v2_taker_fee_per_share(p,s),C,1.,"STEP1_SMART_FAK")
  if E and.0<e<.99:
   A=float(cfg.get("min_elastic_usd",g))
   for B in(g,A):
    if B<b and f>=B-1e-6:
     aa=round(B/b,4);i=round(max(e,j+min(.02,T*aa)),4)
     if i<=c and i<=l:return(i,v2_taker_fee_per_share(i,s),round(C+.05,3),aa,"STEP2_ELASTIC_DOWNSNAP")
  if(M and am>=G and(c+.01)<=(l+1e-6)and f>=g):
   x=round(min(l,c+N),4)
   if x>c+1e-6:
    an=round(C+.15,3);al=_clip_at_or_after(U,an,(an,Q,L,e));S=round(min(.99,float(al[3])+m),4)
    if(j-S)>=.04:return None
    Z=1. if f>=b else round(g/b,4);z=round(max(S,j+min(.03,T*Z)),4)
    if.0<S<.99 and z<=x and z<=l:return(z,v2_taker_fee_per_share(z,s),an,Z,"STEP3_FAK_PLUS_2C_FALLBACK")
 if not F and not a:return None
 k=round(C+(.05 if a else.2),3);u=_clip_at_or_after(U,k,(k,Q,L,e));o=float(u[3]);y=float(u[2])if float(u[2])>.0 else L;ab=float(u[1])
 if n>.0 and ab<n*(1.-w):return None
 if o<=ah+.005 or(j-o)>=.04:return None
 if a:X=round(o-y,4);d=round(min(l,o-.01,y+(.01 if X>=.02 else.0)),2)
 else:d=round(min(l,o-.01,max(y,j)),2)
 if d<ah or d>=o-1e-6:return None
 h=bool(cfg.get("use_complement_shield",a));v=float(cfg.get("max_maker_join_queue_usd",45.));W=float(cand.get("l1_bid_usd",.0)or.0)
 if h and d<=y+1e-6 and W>v:return None
 ad={round(float(r[0]),3):float(r[4])for r in(cand.get("micro_clips_opp")or cand.get("micro_clips")or())if Z0(r,(list,tuple))and len(r)>=5 and float(r[4])>.0};D=float(cand.get("opp_bid_t0",.0)or.0)
 if h and D>.0 and round(1.-D,4)<=d-1e-6:return None
 O=(-.2*v2_taker_fee_per_share(d,s)if bool(cfg.get("include_maker_rebate",False))else.0);ac=float(cfg.get("maker_ttl_s",6.))if a else I;aj=1. if f>=b else round(g/b,4);Y=k+ac;ak="HYBRID_MAKER_FIRST"if a else"STEP4_PHASE3A_MAKER_RESCUE"
 for ai,ag,ap,ao in U:
  if ai<k-1e-6:continue
  if ai>Y+1e-6:break
  if n>.0 and(ag<=.0 or ag<n*(1.-w)):return None
  if h:
   J=ad.get(round(ai,3),.0)
   if J>.0:
    P=round(1.-J,4)
    if P<=d-1e-6 or(ao>d+1e-6 and P<=d+1e-6):return None
  if.0<ao<=d:return(d,round(O,6),round(ai,3),aj,ak)
 return None
def compute_d1_legging_drag_haircut(shares,box_cost_net,avail_a_shares,avail_b_shares,px_a,px_b,fee_rate_a=DEFAULT_FEE_RATE,fee_rate_b=DEFAULT_FEE_RATE,is_4h_mixed=False,is_zero_itode=False,unwind_slip_cents=.02):
 m=max(1.,float(shares));g=min(max(.0,float(avail_a_shares)),max(.0,float(avail_b_shares)));c=g/m
 if c<1.15:d=.22
 elif c<1.5:d=.16
 elif c<2.25:d=.05
 else:d=.015
 if is_zero_itode:d*=.4
 if is_4h_mixed:d=min(.35,d+.05)
 i=max(.02,min(.98,.5*(float(px_a)+float(px_b))));h=max(.0,.5*(float(fee_rate_a)+float(fee_rate_b)));k=v2_taker_fee_per_share(i,h);l=max(.01,i-float(unwind_slip_cents));j=v2_taker_fee_per_share(l,h);f=float(unwind_slip_cents)+k+j;b=d*f;a=1.-float(box_cost_net);e=a-b;return{"min_depth_mult":round(c,4),"p_leg_miss":round(d,4),"unwind_loss_per_share":round(f,5),"legging_drag_per_pair":round(b,5),"legging_drag_usd":round(m*b,4),"gross_floor_per_pair":round(a,5),"legging_adjusted_net_ev_per_pair":round(e,5),"legging_adjusted_min_profit_usd":round(m*e,4)}
def simulate_d1_box_with_latency_skew(box_cand,policy_cfg,delta_t_ms=150.):
 G=max(5.,float(box_cand.get("shares",12.)));E=float(box_cand.get("leg_a_limit_price",.48));F=float(box_cand.get("leg_b_limit_price",.48));f=float(box_cand.get("leg_a_avail_shares",G*2.));g=float(box_cand.get("leg_b_avail_shares",G*2.));K=str(box_cand.get("leg_a_horizon","15m")).lower();O=str(box_cand.get("leg_b_horizon","5m")).lower();I=float(box_cand.get("leg_a_fee_rate",DEFAULT_FEE_RATE));J=float(box_cand.get("leg_b_fee_rate",DEFAULT_FEE_RATE));c=float(box_cand.get("box_cost_net")or(E+F+v2_taker_fee_per_share(E,I)+v2_taker_fee_per_share(F,J)));u=bool(box_cand.get("corridor_jackpot",False));o=float(policy_cfg.get("min_depth_mult_gate",1.5));h=float(policy_cfg.get("depth_ratio_threshold",1.35));i=str(policy_cfg.get("routing_mode","hybrid_auto"));j=float(policy_cfg.get("max_giveback_frac",.35));v=float(policy_cfg.get("max_box_cost_net",.985));r=min(f,g);C=max(f,g)
 if c>v or(r/G)<o:return{"entered":False,"outcome":"GATED_OUT","pnl_usd":.0,"legged_out":False}
 k=("4h"in(K,O))and(K!=O);A=C/max(r,1e-6)
 if i=="fragile_first":b=True
 elif i=="parallel_2leg":b=False
 else:b=bool(k or A>=h or c>.975)
 s=True
 if k:s=(K!="4h")
 elif g<f:s=False
 if s:P=(E,f,I,float(box_cand.get("depletion_a_per_s",18.)),float(box_cand.get("bid_drop_a",.02)));Q=(F,g,J,float(box_cand.get("depletion_b_per_s",10.)),float(box_cand.get("bid_drop_b",.02)))
 else:P=(F,g,J,float(box_cand.get("depletion_b_per_s",18.)),float(box_cand.get("bid_drop_b",.02)));Q=(E,f,I,float(box_cand.get("depletion_a_per_s",10.)),float(box_cand.get("bid_drop_a",.02)))
 a=float(box_cand.get("base_transit_s",.12));z=max(.0,float(delta_t_ms)/1e3)
 if b:
  l=P[1]-P[3]*a
  if l<G:return{"entered":False,"outcome":"LEG1_CLEAN_ABORT","pnl_usd":.0,"legged_out":False}
  p=Q[1]-Q[3]*(a+z);e=P;t=p>=G
 else:
  l=P[1]-P[3]*(a+.25*z);p=Q[1]-Q[3]*(a+.25*z)
  if l>=G and p>=G:t=True;e=P
  elif l<G and p<G:return{"entered":False,"outcome":"BOTH_MISSED_CLEAN","pnl_usd":.0,"legged_out":False}
  else:t=False;e=P if l>=G else Q
 if t:m=2. if u else 1.;R=round(G*(m-c),4);return{"entered":True,"outcome":"BOX_LOCKED","pnl_usd":R,"legged_out":False}
 B,_,N,_,w=e;L=v2_taker_fee_per_share(B,N);q=max(.01,1.-c);n=max(.01,min(.03,j*q*2.));d=max(.02,round(B-w,4));x=round(max(.02,B-n),4)
 if d>=x:D=d;y="LEGGED_OUT_STAGE1"
 else:D=max(.02,round(max(B*.85,d-.015),4));y="LEGGED_OUT_STAGE2"
 H=v2_taker_fee_per_share(D,N);M=round(G*((D-B)-L-H),4);return{"entered":True,"outcome":y,"pnl_usd":M,"legged_out":True}
def _default_d1_calibration_events(data_dir=None):
 f=[];a={"SINGLE_LEG_MAKER_LOCK","SINGLE_LEG_LOCK","NEGRISK_CONVERT","MULTI_LEG_BUNDLE","CTF_OVERROUND","COMPLETE_SET"}
 if data_dir is not None:
  for h in(Path(data_dir)/"d1_live_box_candidates.jsonl.1",Path(data_dir)/"d1_live_box_candidates.jsonl"):
   if not h.exists():continue
   try:c=h.read_text(encoding="utf-8",errors="ignore").splitlines()
   except Exception:c=[]
   for t in c:
    if not t.strip():continue
    try:
     d=json.loads(t)
     if not Z0(d,dict):continue
     m=str(d.get("box_type")or"").strip().upper()
     if m in a:continue
     if m and not(d.get("leg_b_token_id")or d.get("leg_b_avail_shares")is not None):continue
     u=max(5.,float(d.get("shares")or 12.));j=float(d.get("leg_a_avail_shares")or u*1.8);k=float(d.get("leg_b_avail_shares")or u*1.8);f.append({**d,"depletion_a_per_s":round(max(4.,.32*j),2),"depletion_b_per_s":round(max(4.,.24*k),2),"bid_drop_a":.02 if float(d.get("box_cost_net")or.98)<=.98 else.03,"bid_drop_b":.02})
    except Exception:continue
 if len(f)>=36:return f
 i=[];b=[(.968,36.,34.,"15m","5m",14.,12.,.015,False),(.974,19.,42.,"15m","5m",22.,10.,.02,False),(.991,13.5,28.,"15m","5m",24.,14.,.03,False),(.976,38.,20.,"4h","15m",10.,26.,.025,False),(.964,30.,29.,"15m","5m",12.,12.,.015,True),(.982,16.,35.,"4h","15m",28.,12.,.03,False)]
 for p in range(60):e,j,k,q,r,n,o,l,s=b[p%len(b)];g=(p%5-2)*.0015;i.append({"shares":12.,"box_cost_net":round(e+g,4),"leg_a_limit_price":round(.5*(e+g)-.01,4),"leg_b_limit_price":round(.5*(e+g)-.01,4),"leg_a_avail_shares":j,"leg_b_avail_shares":k,"leg_a_horizon":q,"leg_b_horizon":r,"depletion_a_per_s":n,"depletion_b_per_s":o,"bid_drop_a":l,"bid_drop_b":.02,"corridor_jackpot":bool(s and(p%12==4))})
 return i
def _score_d1_slice(events,cfg,skew_grid_ms=(.0,1e2,2e2,4e2)):
 c=[];b=0;a=0
 for g in events:
  for d in skew_grid_ms:
   r=simulate_d1_box_with_latency_skew(g,cfg,delta_t_ms=d)
   if r["entered"]:
    a+=1;c.append(float(r["pnl_usd"]))
    if r["legged_out"]:b+=1
 f=sum(x for x in c if x>.0);e=abs(sum(x for x in c if x<=.0));h=f/e if e>1e-6 else(99. if f>.0 else.0);return{"entered":a,"net_pnl_usd":round(sum(c),3),"profit_factor":round(h,3),"legged_out_count":b,"legged_out_rate":round(b/max(a,1),4)}
def calibrate_d1_box_wfo(box_events=None,data_dir=None,purge_gap=3):
 g=list(box_events)if box_events is not None else _default_d1_calibration_events(data_dir);n=len(g);v=max(4,int(.5*n));l=min(n,v+purge_gap);k=max(l+2,int(.75*n));t=min(n,k+purge_gap);r=g[:v];s=g[l:k];q=g[t:];e=-1e9;a={"routing_mode":"hybrid_auto","depth_ratio_threshold":1.35,"min_depth_mult_gate":1.5,"max_giveback_frac":.35,"max_box_cost_net":.985};c={};h={};f=0
 for u in("hybrid_auto","fragile_first","parallel_2leg"):
  for w in(1.2,1.35,1.5):
   for p in(1.15,1.5,1.75):
    for o in(.25,.35,.5):
     d={"routing_mode":u,"depth_ratio_threshold":w,"min_depth_mult_gate":p,"max_giveback_frac":o,"max_box_cost_net":.985};f+=1;i=_score_d1_slice(r,d);j=_score_d1_slice(s,d)
     if i["entered"]<4 or j["entered"]<2:continue
     x=(min(i["net_pnl_usd"],j["net_pnl_usd"])+.25*(i["net_pnl_usd"]+j["net_pnl_usd"])-8.*max(i["legged_out_rate"],j["legged_out_rate"]))
     if x>e:e=x;a=d;c=i;h=j
 if not c:c=_score_d1_slice(r,a);h=_score_d1_slice(s,a)
 m=_score_d1_slice(q,a);b=_score_d1_slice(q,{"routing_mode":"parallel_2leg","depth_ratio_threshold":1.5,"min_depth_mult_gate":1.,"max_giveback_frac":.25,"max_box_cost_net":.995});return{"events_total":n,"purge_gap_events":purge_gap,"grid_configs_evaluated":f,"selected_d1_policy":a,"train":c,"val":h,"sealed_holdout":m,"unfiltered_parallel_holdout_baseline":b}
def compute_d1_maker_anchor_drag_haircut(shares,pair_eff,bid_anc,hdg_px,hdg_avail_shares,fee_rate_anc=DEFAULT_FEE_RATE,fee_exponent_anc=1.,queue_front=True,is_4h_mixed=False,scratch_slip_cents=.015):
 j=max(1.,float(shares));e=max(.0,float(hdg_avail_shares))/j
 if e<1.5:b=.14
 elif e<2.5:b=.055
 else:b=.02
 if not queue_front:b=min(.3,b+.025)
 if is_4h_mixed:b=min(.3,b+.02)
 h=max(.01,float(bid_anc)-float(scratch_slip_cents));i=v2_taker_fee_per_share(h,fee_rate_anc,fee_exponent_anc);c=(float(bid_anc)-h)+i;a=b*c;d=1.-float(pair_eff);g=d-a;f=.2*v2_taker_fee_per_share(float(bid_anc),fee_rate_anc,fee_exponent_anc);return{"hdg_depth_mult":round(e,4),"p_hedge_miss_250ms":round(b,4),"scratch_loss_per_share":round(c,5),"legging_drag_per_pair":round(a,5),"legging_drag_usd":round(j*a,4),"gross_floor_per_pair":round(d,5),"legging_adjusted_net_ev_per_pair":round(g,5),"legging_adjusted_min_profit_usd":round(j*g,4),"maker_rebate_20pct_est_usd":round(j*f,4)}
def _default_d1_maker_leg1_events():
 a=[("UP",.48,.5,.12,.48,85.,.6,True,.0,18.),("DOWN",.48,.49,.18,.49,95.,-.8,True,.0,18.),("UP",.48,.49,-.48,.49,60.,-4.2,True,.04,18.),("UP",.964,.999,.1,.019,32.,.4,True,.0,15.),("DOWN",.47,.49,.05,.49,70.,3.8,True,.03,18.),("UP",.46,.48,.22,.5,18.,.3,True,.02,18.)];i=[]
 for h in range(60):g,l,j,c,k,f,d,e,b,n=a[h%len(a)];m=(h%3-1)*.001;i.append({"anc_side":g,"bid_anc":round(l,3),"ask_anc":round(j,3),"obi_anc":round(c+m*10.,3),"ask_hdg":round(k,3),"hdg_shares":f,"spot_ret_bps":d,"passive_fill":e,"hdg_jump_on_adverse":b,"shares":n,"fee_rate":DEFAULT_FEE_RATE})
 return i
def simulate_d1_maker_leg1_box(ev,cfg):
 f=float(ev["bid_anc"]);i=float(ev["ask_anc"]);u=float(ev.get("obi_anc",.0));v=float(ev["ask_hdg"]);w=float(ev["hdg_shares"]);G=max(5.,float(ev.get("shares",18.)));F=float(ev.get("fee_rate",DEFAULT_FEE_RATE));E=str(ev.get("anc_side","UP")).upper();e=float(ev.get("spot_ret_bps",.0))
 def c(p):p=round(float(p),4);return(math.floor((p+1e-9)*1e2)/1e2)if(.04+1e-9<p<.96-1e-9)else(math.floor((p+1e-9)*1e3)/1e3)
 z=.001 if(f>=.96 or f<.04)else.01;C=.001 if(i>.96 or i<=.04)else.01;h=c(f+z);l=c(i-C);H=round(i-f,4);k=bool(cfg.get("allow_join_1c_mid",True));s=float(cfg.get("min_obi_join_1c",-.15));r=float(cfg.get("min_obi_any",-.35));n=float(cfg.get("min_hdg_depth_mult",2.5));d=float(cfg.get("max_post_net",.988));j=float(cfg.get("adverse_spot_cancel_bps",2.5))
 if u<r or w<max(15.,n*G):return{"posted":False,"filled":False,"hedged":False,"pnl_usd":.0,"scratched":False}
 if h<=l+1e-9 and h>f+1e-9:o=min(h,l);m=True
 elif k and H>=.01-1e-9 and.15<=i<=.85 and u>=s:o=c(f);m=False
 else:return{"posted":False,"filled":False,"hedged":False,"pnl_usd":.0,"scratched":False}
 q=v+v2_taker_fee_per_share(v,F);A=c(d-q);a=min(o,A)
 if a<round(f-(z if m else.0),3)or a<=.02 or a>=i:return{"posted":False,"filled":False,"hedged":False,"pnl_usd":.0,"scratched":False}
 if not(.9<=(a+q)<=d):return{"posted":False,"filled":False,"hedged":False,"pnl_usd":.0,"scratched":False}
 t=(-e)if E=="UP"else e
 if t>j:return{"posted":True,"filled":False,"hedged":False,"pnl_usd":.0,"scratched":False}
 if not ev.get("passive_fill",True):return{"posted":True,"filled":False,"hedged":False,"pnl_usd":.0,"scratched":False}
 b=round(v+(float(ev.get("hdg_jump_on_adverse",.0))if t>1.5 else.0),4);g=a+b+v2_taker_fee_per_share(b,F)
 if.9<=g<=.995:D=compute_d1_maker_anchor_drag_haircut(shares=G,pair_eff=g,bid_anc=a,hdg_px=b,hdg_avail_shares=w,fee_rate_anc=F,queue_front=m);return{"posted":True,"filled":True,"hedged":True,"scratched":False,"pnl_usd":round(G*(1.-g),4),"adj_pnl_usd":D["legging_adjusted_min_profit_usd"]}
 y=max(.01,a-max(.015,float(ev.get("hdg_jump_on_adverse",.02))));B=y-v2_taker_fee_per_share(y,F);x=round(G*(B-a),4);return{"posted":True,"filled":True,"hedged":False,"scratched":True,"pnl_usd":x,"adj_pnl_usd":x}
def calibrate_d1_maker_leg1_wfo(maker_events=None,purge_gap=3):
 d=list(maker_events)if maker_events is not None else _default_d1_maker_leg1_events();n=len(d);y=max(4,int(.5*n));m=min(n,y+purge_gap);l=max(m+2,int(.75*n));w=min(n,l+purge_gap);u,v,t=d[:y],d[m:l],d[w:]
 def c(sub,cfg):E=[simulate_d1_maker_leg1_box(e,cfg)for e in sub];n=[r for r in E if r["filled"]];F=[r for r in n if r["hedged"]];B=[r for r in n if r["scratched"]];C=sum(float(r.get("adj_pnl_usd",r["pnl_usd"]))for r in n);D=sum(float(r["pnl_usd"])for r in n);return{"posted":sum(1 for r in E if r["posted"]),"fills":len(n),"wins":len(F),"scratches":len(B),"win_rate_pct":round(1e2*len(F)/len(n),2)if n else.0,"raw_pnl_usd":round(D,4),"legging_adjusted_pnl_usd":round(C,4)}
 g=-1e9;a={"allow_join_1c_mid":True,"min_obi_join_1c":-.15,"min_obi_any":-.35,"min_hdg_depth_mult":2.5,"adverse_spot_cancel_bps":2.5,"max_post_net":.988};b={};f={};k=0
 for s in(True,False):
  for p in(2.,2.5,5.):
   for x in(-.15,-.4):
    for z in(1.5,2.5):
     j={"allow_join_1c_mid":s,"min_obi_join_1c":x,"min_obi_any":-.35,"min_hdg_depth_mult":z,"adverse_spot_cancel_bps":p,"max_post_net":.988};k+=1;h,i=c(u,j),c(v,j)
     if h["fills"]<3 or i["fills"]<2:continue
     A=(min(h["legging_adjusted_pnl_usd"],i["legging_adjusted_pnl_usd"])+.3*(h["legging_adjusted_pnl_usd"]+i["legging_adjusted_pnl_usd"])-6.*(h["scratches"]+i["scratches"]))
     if A>g:g,a,b,f=A,j,h,i
 if not b:b,f=c(u,a),c(v,a)
 q=c(t,a);o=c(t,{"allow_join_1c_mid":True,"min_obi_join_1c":-1.,"min_obi_any":-1.,"min_hdg_depth_mult":1.,"adverse_spot_cancel_bps":99.,"max_post_net":.992});return{"events_total":n,"purge_gap_events":purge_gap,"grid_configs_evaluated":k,"selected_maker_leg1_policy":a,"train":b,"val":f,"sealed_holdout":q,"unguarded_maker_holdout_baseline":o}
def compute_v395_pricing_and_twap_gate(cand,*,df=None,jump_vol_mult=1.,use_kemna_vorst=False):
 from src.polymarket_research.exact_twap_lock_engine import(compute_kemna_vorst_twap_sigma_rem as b,compute_unit_variance_student_t_cdf as a);j=float(cand.get("cushion_oracle",cand.get("cushion_min",.0))or.0);k=max(5.,float(cand.get("tte",3e2)or 3e2));c=max(.00025,float(cand.get("sigma_rem",.002)or.002));i=c/math.sqrt(max(k,1.)/3600.)
 if use_kemna_vorst and str(cand.get("hz")or"")in("5m","15m"):d=max(.00018,b(i,k,window_sec=60.))
 else:d=c
 f=d*max(.5,float(jump_vol_mult));h=j/f;l=min(1.,max(.0,float(cand.get("shock_ofi",.0)or.0)));e=h+.25*l
 if df is None or math.isinf(float(df))or float(df)>1e2:g=.5*(1.+math.erf(e/math.sqrt(2.)))
 else:g=a(e,df=float(df))
 return round(h,5),round(max(.01,min(.995,g)),5)
def run_wfo_post_selection_diagnostics(*,cands,dev_cands,holdout_cands,best_cfg,best_tr,best_vl,best_hold_500,stage2_results,data_dir,purge_sec,evaluate_portfolio_fn,prefilter_fn,dev_score_fn,simulate_single_fn):
 import itertools;import random;import statistics;b=sorted(cands,key=lambda x:x["t0"]);ax=len(b);B=6;l=[]
 for av in range(B):aD=int((av/B)*ax);aS=int(((av+1)/B)*ax)-1;l.append((b[aD]["t0"],b[max(aD,aS)]["t0"]))
 e=[]
 for aL,aK in[(.55,.8),(.55,.82),(.55,.85)]:
  for aY in[.65,.85,1.05]:
   for aQ in[4e-4,6e-4]:
    for a0 in[.01,.02]:
     for aR in["single_95","two_tranche_14_98","two_tranche_95_98","hold_98"]:
      for a3,a2,a6,a4 in[("spot_persist",None,9e-4,18.),("hybrid_persist",.12,6e-4,15.)]:e.append({"assets":("BTC","ETH"),"horizons":("15m","1h"),"min_tte_15m":90.,"max_tte_15m":480.,"min_tte_1h":150.,"max_tte_1h":1200.,"min_px":aL,"max_px":aK,"max_spread":.03,"min_l1_usd":20.,"min_cushion":aQ,"min_z":aY,"min_ofi":.6,"use_venue_veto":True,"use_cl_proxy":True,"entry_mode":"taker_fak","fak_buffer":a0,"exit_policy":aR,"ratchet_arm":a2,"ratchet_drop":.06,"salvage_mode":a3,"wrong_side_thresh":a6,"salvage_persist_s":a4,"clob_drop_thresh":.22,"final_45s_unwind":False})
 w=prefilter_fn(b,{"assets":("BTC","ETH"),"horizons":("15m","1h"),"min_tte_15m":90.,"max_tte_15m":480.,"min_tte_1h":150.,"max_tte_1h":1200.,"min_px":.55,"max_px":.85,"max_spread":.03,"min_l1_usd":20.,"min_cushion":4e-4,"min_z":.65,"min_ofi":.6,"use_venue_veto":True,"use_cl_proxy":True});d=[]
 for az,aA in itertools.combinations(range(B),2):
  T=[l[az],l[aA]];o=[c for c in w if all((c["exp_ts"]<(ts_i-purge_sec))or(c["t0"]>(te_i+purge_sec))for ts_i,te_i in T)];G=[]
  for aB in(az,aA):a5,aZ=l[aB];aj=purge_sec if(aB>0 and(aB-1)not in(az,aA))else.0;ad=purge_sec if(aB<B-1 and(aB+1)not in(az,aA))else.0;aH,aG=a5+aj,aZ-ad*.25;G.extend(c for c in w if aH<=c["t0"]<=aG and c["exp_ts"]<=aZ)
  G.sort(key=lambda x:x["t0"]);aF=len(o);N=o[int(.7*aF)]["t0"]if aF>=20 else.0;aI=[c for c in o if c["exp_ts"]<=N];aJ=[c for c in o if c["t0"]>=(N+purge_sec)];i=e[0];h=-1e9
  for t in e:
   ah=evaluate_portfolio_fn(aI,t,latency_mode="500ms")
   if ah["trades"]<20 or ah["total_pnl"]<=0 or ah["profit_factor"]<1.2:continue
   ai=evaluate_portfolio_fn(aJ,t,latency_mode="500ms")
   if ai["trades"]<8 or ai["total_pnl"]<=0 or ai["profit_factor"]<1.15:continue
   am=dev_score_fn(ah,ai)
   if am>h:h,i=am,t
  if h<=-1e8:
   for t in e:
    U=evaluate_portfolio_fn(o,t,latency_mode="500ms")
    if U["trades"]>=25 and U["total_pnl"]>0:
     am=dev_score_fn(U,U)
     if am>h:h,i=am,t
  I=evaluate_portfolio_fn(G,i,latency_mode="500ms");ae=evaluate_portfolio_fn(G,i,latency_mode="500ms",max_concurrent=1,ticket_usd=12.);d.append({"test_groups":[az,aA],"fitted_exit_policy":i["exit_policy"],"fitted_min_z":i["min_z"],"trades":I["trades"],"total_pnl":I["total_pnl"],"seed_12_c1_pnl":ae["total_pnl"],"win_rate":I["win_rate"],"profit_factor":I["profit_factor"],"sharpe":I["sharpe"],"wipeout_rate":I["wipeout_rate"]})
 f=[s["total_pnl"]for s in d];F=[s["seed_12_c1_pnl"]for s in d];X={"mode":"GENUINE_OUT_OF_SAMPLE_REFIT_CPCV_6_2","n_groups":6,"k_test_groups":2,"apriori_grid_size":len(e),"total_combinations":len(d),"positive_combinations":sum(1 for x in f if x>0),"positive_rate":round(sum(1 for x in f if x>0)/max(len(d),1),4),"seed_12_c1_positive_combinations":sum(1 for x in F if x>0),"median_oos_trades":int(statistics.median(s["trades"]for s in d)),"median_oos_pnl_usd":round(statistics.median(f),2),"mean_oos_pnl_usd":round(statistics.mean(f),2),"median_seed_12_c1_oos_pnl_usd":round(statistics.median(F),2),"min_oos_pnl_usd":round(min(f),2),"median_oos_pf":round(statistics.median(s["profit_factor"]for s in d),3),"median_oos_sharpe":round(statistics.median(s["sharpe"]for s in d),3),"splits":d};g=set();ay=data_dir/"verified_gamma_resolutions.json"
 if ay.exists():
  try:
   for a1,ap in json.loads(ay.read_text(encoding="utf-8")).items():
    if Z0(ap,dict)and(ap.get("oracle_mismatch")or ap.get("mismatch")or(ap.get("binance_winner")and ap.get("winner")and ap.get("binance_winner")!=ap.get("winner"))):g.add(str(a1))
  except Exception:pass
 for au in("ground_truth_resolutions.jsonl","ground_truth_resolutions_eth.jsonl","ground_truth_resolutions_sol.jsonl"):
  aE=data_dir/au
  if aE.exists():
   try:
    for ln in aE.read_text(encoding="utf-8",errors="replace").splitlines():
     if ln.strip():
      P=json.loads(ln)
      if P.get("oracle_mismatch")or(P.get("binance_winning_outcome")and P.get("gamma_winning_outcome")and P.get("binance_winning_outcome")!=P.get("gamma_winning_outcome")):g.add(str(P.get("market_id")))
   except Exception:pass
 for H in b:
  if H["path"]:
   an,R,_,_,_=H["path"][-1]
   if an<=30. and abs(R)>=1e-5 and((R>0)!=bool(H["won"])):g.add(str(H.get("mid")))
  if str(H.get("mid"))in g:H["oracle_mismatch"]=True
 q=[c for c in b if c.get("oracle_mismatch")];aq=evaluate_portfolio_fn(q,dict(best_cfg,use_cl_proxy=False),latency_mode="500ms");aw=evaluate_portfolio_fn(q,dict(best_cfg,use_cl_proxy=True),latency_mode="500ms");S=evaluate_portfolio_fn(b,dict(best_cfg,use_cl_proxy=False),latency_mode="500ms");J=evaluate_portfolio_fn(b,dict(best_cfg,use_cl_proxy=True),latency_mode="500ms");A=dict(best_cfg)
 if not str(A.get("exit_policy","")).startswith("two_tranche"):A["exit_policy"]="two_tranche_12_98"
 L=evaluate_portfolio_fn(b,dict(A,t2_post_lag_s=5.),latency_mode="500ms");Q=evaluate_portfolio_fn(b,dict(A,t2_post_lag_s=.05),latency_mode="500ms");E=evaluate_portfolio_fn(b,dict(A,t2_post_lag_s=.0),latency_mode="500ms");C={"mismatch_markets_identified":len(g),"mismatch_candidates_total":len(q),"mismatch_raw_trades":aq["trades"],"mismatch_raw_pnl":aq["total_pnl"],"mismatch_cl_proxy_trades":aw["trades"],"mismatch_cl_proxy_pnl":aw["total_pnl"],"full_dataset_raw_pnl":S["total_pnl"],"full_dataset_raw_pf":S["profit_factor"],"full_dataset_cl_proxy_pnl":J["total_pnl"],"full_dataset_cl_proxy_pf":J["profit_factor"],"blueprint1_tranche2_comparison":{"delayed_5s_pnl":L["total_pnl"],"delayed_5s_pf":L["profit_factor"],"inline_50ms_pnl":Q["total_pnl"],"inline_50ms_pf":Q["profit_factor"],"concurrent_0ms_pnl":E["total_pnl"],"concurrent_0ms_pf":E["profit_factor"]}};a=[p/15. for p in(best_vl["pnls"]+best_hold_500["pnls"])]
 if len(a)<20:a=[p/15. for p in best_tr["pnls"]]
 def j(label,start_eq,base_pct,min_tkt,floor_u,seed_cap=.0,corr_p=.0):
  k=random.Random(20261025);s=0;c,v=[],[];a7=max(1,len(a))
  for _ in range(10000):
   eq,pk,a8,x,p=start_eq,start_eq,.0,False,0
   while p<50 and a:
    if eq<floor_u:x=True;break
    if seed_cap>.0 and eq<seed_cap:eq+=min(eq,12.)*a[k.randrange(a7)];p+=1
    else:
     a9=min(eq,max(min_tkt,round(eq*base_pct,2)))
     if corr_p>.0 and k.random()<corr_p and(p+1)<50:r1=a[k.randrange(a7)];r2=r1 if k.random()<.75 else a[k.randrange(a7)];eq+=a9*r1+(a9*.54)*r2;p+=2
     else:eq+=a9*a[k.randrange(a7)];p+=1
    pk=max(pk,eq);a8=max(a8,pk-eq)
    if eq<floor_u:x=True;break
   if x:s+=1
   c.append(eq);v.append(a8)
  c.sort();v.sort();return{"policy":label,"start_equity_usd":start_eq,"floor_usd":floor_u,"halt_prob_50_trades":round(s/10000,4),"median_terminal_equity_usd":round(c[5000],2),"p05_terminal_equity_usd":round(c[500],2),"p95_terminal_equity_usd":round(c[9500],2),"p95_max_drawdown_usd":round(v[9500],2)}
 ac=[j("v3.7_UNPATCHED_22PCT_FLOOR65_CONC2",76.49,.22,12.,65.,corr_p=.25),j("CENTRAL_CFG_18PCT_FLOOR66.67_CONC2",76.49,.18,12.,66.67,corr_p=.25),j("v3.8_SEED_SURVIVAL_$12_CONC1_BELOW88_FLOOR48",76.49,.18,12.,48.,seed_cap=88.,corr_p=.15),j("v3.8_SEED_SURVIVAL_$12_CONC1_BELOW88_FLOOR52",76.49,.18,12.,52.,seed_cap=88.,corr_p=.15)];y=[];z=set()
 for sc,Y,aW,aX,_ in stage2_results:
  aC=(Y["assets"],Y["horizons"],Y["min_px"],Y["max_px"],Y["min_z"],Y["min_cushion"],Y["entry_mode"],Y["exit_policy"])
  if aC in z:continue
  z.add(aC);aT=evaluate_portfolio_fn(holdout_cands,Y,latency_mode="500ms");y.append({"score":round(sc,2),"config":{k:(list(v)if Z0(v,tuple)else v)for k,v in Y.items()},"train":{k:v for k,v in aW.items()if k!="pnls"},"val":{k:v for k,v in aX.items()if k!="pnls"},"holdout":{k:v for k,v in aT.items()if k!="pnls"}})
  if len(y)>=5:break
 n={};al=data_dir/"live_harvester_state.json"
 if al.exists():
  st=json.loads(al.read_text(encoding="utf-8"));D=st.get("closed_positions",[]);M={c["event_id"]:c for c in cands};Z,K,m,u=.0,0,0,0;r=[]
  for ao in D:
   W=float(ao.get("net_pnl_usd")or.0);a_=str(ao.get("event_id")or"");aP=str(ao.get("trade_id")or"");ak=M.get(a_)
   if not ak:continue
   K+=1;aO=simulate_single_fn(ak,best_cfg,latency_mode="500ms");at=float(ao.get("notional_usd")or 15.)
   if aO is None:
    af,V=.0,"VETOED_AT_ENTRY"
    if W<0:m+=1
    else:u+=1
   else:af,V=round(aO[0]*at,2),aO[1]
   Z+=af
   if"6076647"in aP or"6082720"in aP or W<=-15.:r.append({"trade_id":aP,"entry_price":ao.get("entry_price"),"max_seen_bid":ao.get("max_seen_bid"),"actual_pnl_usd":round(W,2),"actual_close_reason":ao.get("close_reason"),"wfo_counterfactual_pnl_usd":af,"wfo_counterfactual_action":V})
  n={"total_live_closed_trades":len(D),"matched_to_trigger_dataset":K,"actual_matched_subset_pnl_usd":round(sum(float(p.get("net_pnl_usd")or.0)for p in D if str(p.get("event_id")or"")in M),2),"wfo_optimal_counterfactual_pnl_usd":round(Z,2),"filtered_out_losing_trades":m,"filtered_out_winning_trades":u,"wipeout_trades_counterfactual":r}
 aa=[];ag=len(dev_cands)
 if ag>=100:
  for ar,(aV,aU)in enumerate([(.25,.43),(.43,.62),(.62,.81),(.81,1.)],start=1):aM=dev_cands[int(aV*ag)]["t0"];aN=dev_cands[min(ag-1,int(aU*ag)-1)]["t0"];ab=[c for c in dev_cands if(aM+purge_sec)<=c["t0"]<=aN];O=evaluate_portfolio_fn(ab,best_cfg,latency_mode="500ms");aa.append({"fold":ar,"oos_candidates":len(ab),"trades":O["trades"],"total_pnl":O["total_pnl"],"win_rate":O["win_rate"],"profit_factor":O["profit_factor"],"wipeout_rate":O["wipeout_rate"]})
 return{"cpcv_summary":X,"chainlink_proxy_audit":C,"bankroll_mc":ac,"top5_summary":y,"live_counterfactual":n,"cv_folds":aa}
def run_subhourly_v395_wfo_ablation_suite(cands,evaluate_portfolio_fn,purge_sec=9e2):
 q=sorted([c for c in cands if c.get("hz")=="15m"],key=lambda x:x["t0"]);p=sorted([c for c in cands if c.get("hz")=="5m"],key=lambda x:x["t0"])
 def g(items,embargo):
  if len(items)<12:return list(items),[],[]
  r=[c["t0"]for c in items];x=r[int(.5*len(r))];y=r[int(.75*len(r))];E=[c for c in items if c["exp_ts"]<=x];F=[c for c in items if c["t0"]>=(x+embargo)and c["exp_ts"]<=y];D=[c for c in items if c["t0"]>=(y+embargo)];return E,F,D
 d,e,b=g(q,purge_sec);z,A,w=g(p,max(3e2,purge_sec*.5));f=[c for c in(d+e)if 60.<=c["tte"]<=480. and.75<=abs(c.get("z_oracle",.0))<=2.5];h=[c for c in b if 60.<=c["tte"]<=480. and.75<=abs(c.get("z_oracle",.0))<=2.5]
 def t(rows,df_v,jvm):
  if not rows:return.25
  c=.0
  for r in rows:_,x=compute_v395_pricing_and_twap_gate(r,df=df_v,jump_vol_mult=jvm,use_kemna_vorst=True);y=1. if r.get("won")else.0;c+=(x-y)**2
  return round(c/len(rows),6)
 l=[];k={"df":None,"jump_vol_mult":1.,"dev_brier":1.}
 for m in(None,4.,6.,8.):
  for j in(1.,1.15,1.25):
   s=t(f,m,j);v=t(h,m,j);u={"df":"gaussian"if m is None else m,"jump_vol_mult":j,"dev_n":len(f),"dev_brier":s,"holdout_n":len(h),"holdout_brier":v};l.append(u)
   if s<k["dev_brier"]:k={"df":u["df"],"jump_vol_mult":j,"dev_brier":s,"holdout_brier":v}
 o={"assets":("BTC","ETH","SOL"),"horizons":("15m",),"min_tte_15m":90.,"max_tte_15m":480.,"min_tte_5m":60.,"max_tte_5m":180.,"min_tte_1h":150.,"max_tte_1h":6e2,"min_px":.55,"max_px":.81,"max_spread":.03,"min_l1_usd":12.,"min_cushion":6e-4,"min_z":.78,"min_ofi":.6,"use_venue_veto":True,"use_cl_proxy":True,"entry_mode":"cascade_v4","fak_buffer":.02,"cascade_ticket_usd":16.5,"elastic_downsnap_usd":12.,"min_elastic_usd":8.,"exit_policy":"hold_98","ratchet_arm":None,"ratchet_drop":.06,"salvage_mode":"spot_persist","wrong_side_thresh":9e-4,"salvage_persist_s":18.,"clob_drop_thresh":.3,"final_45s_unwind":False}
 def a(label,overrides,slices):c={**o,**overrides};E,F,D=slices;x=evaluate_portfolio_fn(E,c,latency_mode="500ms")if E else{"trades":0,"total_pnl":.0,"profit_factor":.0,"win_rate":.0};y=evaluate_portfolio_fn(F,c,latency_mode="500ms")if F else{"trades":0,"total_pnl":.0,"profit_factor":.0,"win_rate":.0};r=evaluate_portfolio_fn(D,c,latency_mode="500ms")if D else{"trades":0,"total_pnl":.0,"profit_factor":.0,"win_rate":.0};return{"label":label,"train":{"trades":x["trades"],"pnl":x["total_pnl"],"pf":x["profit_factor"],"wr":x["win_rate"]},"val":{"trades":y["trades"],"pnl":y["total_pnl"],"pf":y["profit_factor"],"wr":y["win_rate"]},"sealed_holdout":{"trades":r["trades"],"pnl":r["total_pnl"],"pf":r["profit_factor"],"wr":r["win_rate"]}}
 n=[a("BASELINE_15M_CASCADE_TAKER_90_480",{},(d,e,b)),a("KEMNA_VORST_TWAP_BRIDGE_45_480",{"min_tte_15m":45.,"use_kemna_vorst":True},(d,e,b)),a("HYBRID_ZSPLIT_1.15_UNSHIELDED_MAKER",{"hybrid_z_split":True,"z_taker_cut":1.15,"use_complement_shield":False,"include_maker_rebate":False},(d,e,b)),a("HYBRID_ZSPLIT_1.15_COMP_SHIELD_NO_REBATE",{"hybrid_z_split":True,"z_taker_cut":1.15,"use_complement_shield":True,"include_maker_rebate":False},(d,e,b)),a("HYBRID_ZSPLIT_1.15_COMP_SHIELD_WITH_20PCT_REBATE",{"hybrid_z_split":True,"z_taker_cut":1.15,"use_complement_shield":True,"include_maker_rebate":True},(d,e,b)),a("HYBRID_ZSPLIT_1.25_COMP_SHIELD_WITH_20PCT_REBATE",{"hybrid_z_split":True,"z_taker_cut":1.25,"use_complement_shield":True,"include_maker_rebate":True},(d,e,b)),a("STUDENT_T_DF4_UNIT_VAR_JVM_1.15",{"v395_df":4.,"v395_jump_vol_mult":1.15,"use_kemna_vorst":True},(d,e,b)),a("COINBASE_250MS_IMPULSE_VETO_2.5BPS",{"cb_250ms_veto_bps":-2.5},(d,e,b))];i=[]
 if p:
  for B,C in[(("BTC",),"BTC_5M_ONLY"),(("SOL",),"SOL_5M_CANARY"),(("BTC","ETH","SOL"),"ALL_CRYPTO_5M")]:i.append(a(C,{"assets":B,"horizons":("5m",),"min_z":.8,"use_kemna_vorst":True},(z,A,w)))
 return{"counts":{"subhourly_15m_total":len(q),"subhourly_5m_total":len(p)},"splits_15m":{"train":len(d),"val":len(e),"sealed_holdout":len(b)},"splits_5m":{"train":len(z),"val":len(A),"sealed_holdout":len(w)},"brier_calibration_selected_on_dev":k,"brier_calibration_grid":l,"ablations_15m":n,"ablations_5m":i}
# ======================================================================================
# [04/16] MODULE: src/polymarket_research/net_alpha_opportunity_engine.py
# PURPOSE: v4.0 Quote-Survival, Adaptive Maker/Taker Router, C1 Complete-Set & Capital-Efficiency Auction Engine
# ======================================================================================

Z0=isinstance
import json;import math;import os;import threading;import time;from pathlib import Path
try:import orjson as _orjson
except ImportError:_orjson=None
_INV_SQRT2=.7071067811865475
def _norm_cdf(x):return.5*(1.+math.erf(x*_INV_SQRT2))
def is_real_polygon_ctf_token(token_id):s=str(token_id or"").strip();return bool(s and s.isdigit()and len(s)>=20)
def compute_category_taker_fee_per_share(price,fee_rate=.07,fee_exponent=1.):
 if fee_rate<=.0:return.0
 p=max(.001,min(.999,float(price)));return float(fee_rate)*((p*(1.-p))**float(fee_exponent))
def inspect_microstructure_feature_completeness(shock,target_token,token_id=""):
 h=shock.get("pre_shock_features_t0")or{};i=(h.get(target_token)or{})if Z0(h,dict)else{};e=is_real_polygon_ctf_token(token_id or i.get("token_id"));d=(shock.get("shock_source")in("BOUNDARY_LOCK","EXP316_TRACK_A_CONVERGENCE")or shock.get("sleeve")=="SLEEVE_3_STRIKE_CONVERGENCE");f=bool("fee_metadata"in shock or"shock_ofi"in shock or str(shock.get("event_id")or"").startswith("SHOCK_"));a=[];c=bool(float(i.get("best_ask")or.0)>=.995 and float(i.get("ask_size_l1")or.0)<=.0 and i.get("age_bid_ms")is not None)
 if i.get("age_ask_ms")is None and not d and not c:a.append("age_ask_ms")
 if shock.get("shock_ofi")is None and not d and f:a.append("shock_ofi")
 if i.get("obi_l1")is None and not d:a.append("obi_l1")
 if shock.get("coinbase_spot")is None and shock.get("chainlink_proxy_spot")is None:a.append("usd_venue_anchor")
 g=any(k in a for k in("age_ask_ms","shock_ofi"));b=.0
 if e and a:b=min(.06,.015*len(a))
 return{"is_real_ctf_token":e,"complete":len(a)==0,"hard_veto_live":bool(e and g),"missing_fields":a,"uncertainty_haircut":round(b,4)}
def estimate_quote_survival_and_net_alpha(p_win,ask_price,limit_price,p_max,fee_rate=.07,fee_exponent=1.,clob_rtt_ms=240.,age_ask_ms=None,spread=.01,l1_depth_usd=35.,obi_l1=.0,shock_ofi=.8,notional_usd=14.,target_exit_px=.965,expected_salvage_net=.36,uncertainty_haircut=.0,opp_cost_bps=12.,survival_params=None):
 b=round(min(float(limit_price),float(p_max)),4)
 if ask_price<=.0 or b<ask_price-1e-6 or notional_usd<=.0:return{"p_fill":.0,"ev_net_usd":.0,"ev_given_fill_usd":.0,"eff_limit_px":b,"eligible":False}
 n=survival_params or{};x=float(n.get("b0",-.35));q=float(n.get("b_impr_per_cent",.72));w=float(n.get("b_rtt_per_100ms",-.38));o=float(n.get("b_log_depth",.34));u=float(n.get("b_age_stale",.3));v=float(n.get("b_obi",-.35));e=max(.0,(b-float(ask_price))*1e2);p=max(.05,float(clob_rtt_ms)/1e2);m=math.log(max(1.,float(l1_depth_usd)/max(8.,float(notional_usd))))
 if age_ask_ms is None:h=-.35
 elif age_ask_ms<45.:h=-.6
 else:h=min(1.2,(float(age_ask_ms)-1e2)/350.)
 t=(x+q*min(2.5,e)+w*p+o*m+u*h+v*float(obi_l1)-.15*max(.0,(float(spread)-.01)*1e2)-.2*max(.0,abs(float(shock_ofi))-.85));g=1./(1.+math.exp(-max(-12.,min(12.,t))));g=max(.02,min(.98,g));a=min(b,float(ask_price)+.35*max(.0,b-float(ask_price)));r=compute_category_taker_fee_per_share(a,fee_rate,fee_exponent);f=a+r;k=max(.01,min(.995,float(p_win)-float(uncertainty_haircut)));j=k*float(target_exit_px)+(1.-k)*float(expected_salvage_net);d=j-f;s=float(notional_usd)/max(.01,a);c=s*d;l=float(notional_usd)*(float(opp_cost_bps)/1e4);i=g*c-(1.-g)*l;return{"p_fill":round(g,4),"expected_exec_px":round(a,4),"eff_cost_ps":round(f,4),"net_edge_ps":round(d,4),"ev_given_fill_usd":round(c,4),"ev_net_usd":round(i,4),"eff_limit_px":b,"eligible":bool(i>.0 and d>.0)}
def fit_quote_survival_from_ledger(records):
 c=0;f=0;i=[]
 for r in records:
  if not Z0(r,dict):continue
  h=str(r.get("mode")or"")
  if h not in("LIVE_CLOB","FAK_KILLED_NO_MATCH","CLOB_HTTP_400_REJECTION"):continue
  c+=1
  if bool(r.get("success"))or h=="LIVE_CLOB":f+=1
  j=((r.get("details")or{}).get("latency_telemetry")or{});k=float(j.get("clob_http_post_ms")or r.get("latency_ms")or.0)
  if k>.0:i.append(k)
 if c<5:return{"sample_count":c,"empirical_fill_rate":None,"b0":-.35,"median_rtt_ms":240.}
 b=max(.05,min(.95,f/float(c)));a=sorted(i);d=a[len(a)//2]if a else 240.;e=math.log(b/(1.-b));g=max(-1.6,min(1.2,e+.38*(d/1e2)));return{"sample_count":c,"empirical_fill_rate":round(b,4),"median_rtt_ms":round(d,2),"b0":round(g,4)}
def select_maker_taker_skip_route(p_win,best_bid,best_ask,p_max,fee_rate=.07,fee_exponent=1.,notional_usd=14.,clob_rtt_ms=240.,age_ask_ms=350.,l1_ask_usd=40.,l1_bid_usd=40.,obi_l1=.0,shock_ofi=.8,target_exit_px=.965,expected_salvage_net=.36,adverse_markout_cents=.022,verified_maker_rebate_share=.0):
 o=round(float(best_ask)-float(best_bid),4);f=round(min(float(p_max),float(best_ask)+.02),2);d=estimate_quote_survival_and_net_alpha(p_win=p_win,ask_price=best_ask,limit_price=f,p_max=p_max,fee_rate=fee_rate,fee_exponent=fee_exponent,clob_rtt_ms=clob_rtt_ms,age_ask_ms=age_ask_ms,spread=max(.01,o),l1_depth_usd=l1_ask_usd,obi_l1=obi_l1,shock_ofi=shock_ofi,notional_usd=notional_usd,target_exit_px=target_exit_px,expected_salvage_net=expected_salvage_net);h=float(d["ev_net_usd"])if d["eligible"]else-1e-6;e=-1e-6;a=.0;b=.0
 if best_bid>.01 and best_ask>best_bid+.005:
  p=round(best_bid+.01,2)if o>=.02 else round(best_bid,2);a=round(min(p,best_ask-.01,p_max),2)
  if a>=best_bid-1e-6 and.04<=a<best_ask-1e-6:
   c=a>best_bid+1e-6;l=.0 if c else min(3.,l1_bid_usd/max(8.,notional_usd));b=max(.05,min(.65,(.42 if c else.24)*math.exp(-.35*l)));k=.0
   if verified_maker_rebate_share>.0 and fee_rate>.0:k=float(verified_maker_rebate_share)*compute_category_taker_fee_per_share(a,fee_rate,fee_exponent)
   j=a-k;g=max(.01,float(p_win)-float(adverse_markout_cents));m=g*float(target_exit_px)+(1.-g)*float(expected_salvage_net);q=float(notional_usd)/max(.01,a);i=q*(m-j)
   if i>.0:e=b*i
 if h<=.0 and e<=.0:n="SKIP"
 elif h>=e:n="TAKER_PRICE_IMPROVED_FAK"
 else:n="MAKER_POST_ONLY_3P5S"
 return{"route":n,"ev_taker_usd":round(max(.0,h),4),"ev_maker_usd":round(max(.0,e),4),"taker_limit_px":f,"maker_bid_px":a,"p_fill_taker":d["p_fill"],"p_fill_maker":round(b,4)}
def evaluate_optimal_stopping_exit(entry_px,rem_shares=10.,best_bid=.0,best_ask=.0,curr_target_px=.95,tte_sec=60.,obi_l1=.0,v_spot_15s_pct=.0,opp_ask_complement=None,fee_rate=.07,fee_exponent=1.,post_expiry_lock_min=6.,opp_ev_per_dollar_min=.0025,current_maker_px=None,**_unused_kw):
 if current_maker_px is not None:curr_target_px=float(current_maker_px)
 if rem_shares<5. or best_bid<=.0:return{"action":"HOLD_RESTING","target_px":curr_target_px,"reason":"SUB_LOT_OR_NO_BID"}
 d=compute_category_taker_fee_per_share(best_bid,fee_rate,fee_exponent);a=best_bid-d;c=.0
 if opp_ask_complement is not None and.005<=float(opp_ask_complement)<=.98:f=compute_category_taker_fee_per_share(float(opp_ask_complement),fee_rate,fee_exponent);c=1.-float(opp_ask_complement)-f
 if 8.<=tte_sec<=25. and best_bid>=.985 and best_bid>(entry_px+.02):
  g=1.-a;e=best_bid*float(post_expiry_lock_min)*float(opp_ev_per_dollar_min)
  if g<=max(.016,e+.004):return{"action":"PRE_EXPIRY_99C_RECYCLE","target_px":round(max(.98,best_bid),2),"net_proceeds_ps":round(a,5),"taker_fee_ps":round(d,5),"reason":f"Instant pre-rollover cash recycle @ ${best_bid:.3f} (fee=${d:.4f}/sh)"}
 if c>a+.006 and tte_sec<=45. and c>(entry_px+.03):return{"action":"SYNTHETIC_COMPLEMENT_MERGE","target_px":round(float(opp_ask_complement),4),"net_proceeds_ps":round(c,5),"direct_net_ps":round(a,5),"reason":f"Opposite-ask offset yields ${c:.4f}/sh > direct bid ${a:.4f}/sh"}
 if(tte_sec>=30. and curr_target_px>=.945 and best_bid>=.91 and best_bid>(entry_px+.05)and obi_l1<=-.4 and v_spot_15s_pct<=.0):
  b=round(min(curr_target_px-.01,max(entry_px+.06,best_bid+.01)),2)
  if best_ask>.0:b=round(min(b,max(best_bid+.01,best_ask)),2)
  if b<curr_target_px-.005 and b>=.92:return{"action":"OBI_MAKER_STEP_DOWN","target_px":b,"net_proceeds_ps":b,"reason":f"Heavy ask reload (obi_l1={obi_l1:.2f} <= -0.40) at bid=${best_bid:.2f}; stepping 0%-fee Maker TP to ${b:.2f}"}
 return{"action":"HOLD_RESTING","target_px":curr_target_px,"net_proceeds_ps":round(a,5)}
def scan_binary_complete_set_arb(market_id,condition_id,yes_token,no_token,asks_yes_raw,asks_no_raw,target_budget_usd=1e2,fee_rate=.07,fee_exponent=1.,max_complete_set_cost=.994,min_shares=10,max_box_cost_net=None):
 if max_box_cost_net is not None:max_complete_set_cost=float(max_box_cost_net)
 if not market_id or not yes_token or not no_token or str(yes_token)==str(no_token):return{"filled":False,"reason":"INVALID_TOKENS"}
 def j(raw):
  E=[]
  for D in raw or[]:
   if Z0(D,dict):p,s=float(D.get("price")or.0),float(D.get("size")or.0)
   elif Z0(D,(list,tuple))and len(D)>=2:p,s=float(D[0]),float(D[1])
   else:continue
   if p>.0 and s>.0:E.append((p,s))
  E.sort(key=lambda x:x[0]);return E
 d=j(asks_yes_raw);c=j(asks_no_raw)
 if not d or not c:return{"filled":False,"reason":"EMPTY_SIDE_BOOK"}
 y=d[0][0]*d[0][1];w=c[0][0]*c[0][1];b=round(min(y,w),2);i,h=d[0][0],c[0][0];f=(compute_category_taker_fee_per_share(i,fee_rate,fee_exponent)+compute_category_taker_fee_per_share(h,fee_rate,fee_exponent))
 if(i+h+f)>max_complete_set_cost+.015:return{"filled":False,"reason":"NO_UNDERROUND","best_pair_net":round(i+h+f,5)}
 u=sum(s for p,s in d if p<=i+.02);t=sum(s for p,s in c if p<=h+.02);l=int(math.floor(float(target_budget_usd)/max(.1,i+h)));g=int(min(l,math.floor(u),math.floor(t)))
 if g<int(min_shares):return{"filled":False,"reason":"INSUFFICIENT_EQUAL_SHARES","l1_usd":b}
 def e(levels,q_req):
  D=q_req;s=.0;p=.0
  for G,H in levels:
   E=min(D,H);s+=E*G;p=max(p,G);D-=E
   if D<=1e-6:break
  if D>1e-5:return None
  F=s/q_req;x=compute_category_taker_fee_per_share(F,fee_rate,fee_exponent);return F,x,p
 C=e(d,float(g));B=e(c,float(g))
 if C is None or B is None:return{"filled":False,"reason":"DEPTH_WALK_SHORTFALL","l1_usd":b}
 r,n,A=C;q,m,z=B;a=r+n+q+m
 if a>max_complete_set_cost+1e-6:return{"filled":False,"reason":"NET_COST_ABOVE_CAP","box_cost_net":round(a,5),"l1_usd":b}
 o=g*(r+q);v=g*(n+m);k=g*(1.-a);return{"filled":True,"market_id":str(market_id),"condition_id":str(condition_id),"yes_token":str(yes_token),"no_token":str(no_token),"shares":g,"vwap":round(r+q,5),"eff_px":round(a,5),"box_cost_net":round(a,5),"riskless_floor_per_pair":round(1.-a,5),"guaranteed_min_profit_usd":round(k,4),"spent_usd":round(o,2),"fee_usd":round(v,4),"limit_yes":round(A,4),"limit_no":round(z,4),"avail_yes_shares":round(u,2),"avail_no_shares":round(t,2),"l1_usd":b}
def evaluate_cross_oracle_basis_box_ev(spot_px,k_low,k_high,c_taker_net,tte_sec,sigma_1h=.0055,mu_basis_bps=2.,sigma_basis_bps=8.5):
 if spot_px<=.0 or k_low<=.0 or k_high<k_low:return{"eligible":False,"ev_per_pair":-1.,"p_double_loss":1.,"p_double_win":.0}
 h=(k_high-k_low)/k_low;f=max(4e-4,float(sigma_1h)*math.sqrt(max(15.,float(tte_sec))/3600.));j=f*math.sqrt(min(1.,20./max(20.,float(tte_sec))))*.35;l=math.hypot(float(sigma_basis_bps)/1e4,j);m=float(mu_basis_bps)/1e4;n=math.log(k_high/spot_px)/f;o=math.log(k_low/spot_px)/f;i=max(.0,min(1.,_norm_cdf(n)-_norm_cdf(o)));g=_norm_cdf((-h-abs(m))/max(1e-5,l));e=min(1.,.35+.65*math.exp(-abs(math.log(((k_low+k_high)*.5)/spot_px))/f));a=max(5e-4,min(.45,g*e));b=max(.0,i*(1.-g));k=max(.0,1.-b-a);c=2.*b+1.*k;d=c-float(c_taker_net);return{"classification":"PROBABILISTIC_CROSS_ORACLE_RV","is_riskless":False,"p_double_win":round(b,4),"p_single_floor":round(k,4),"p_double_loss":round(a,4),"expected_payout":round(c,4),"ev_per_pair":round(d,4),"expected_net_profit_per_pair":round(d,4),"eligible":bool(d>=.018 and a<=.045)}
_SHM_CACHE_LOCK=threading.Lock();_SHM_READ_CACHE={};_SHM_CREATED_DIRS=set()
def _global_positions_shm_path():
 b=os.environ.get("PM_FAST_TICK_DIR")
 if b:return Path(b)/"pm_global_positions.json"
 a=Path("/dev/shm")
 if a.exists():return a/"pm_global_positions.json"
 return Path(__file__).resolve().parent.parent.parent/"data"/"polymarket"/"pm_global_positions.json"
def read_global_positions_shm(max_age_sec=120.):
 j=_global_positions_shm_path();d=str(j)
 try:n=os.stat(d)
 except OSError:return{"daemons":{}}
 g=n.st_mtime_ns;l=n.st_size;h=id(_orjson);a=None
 with _SHM_CACHE_LOCK:
  b=_SHM_READ_CACHE.get(d)
  if(b is not None and len(b)>=4 and b[0]==g and b[1]==l and b[3]==h):a=b[2]
 try:
  if a is None:
   f=j.read_bytes();i=(_orjson.loads(f)if _orjson is not None else json.loads(f.decode("utf-8")))
   if not Z0(i,dict):return{"daemons":{}}
   c=i.get("daemons")
   if not Z0(c,dict):return{"daemons":{}}
   a=c
   with _SHM_CACHE_LOCK:_SHM_READ_CACHE[d]=(g,l,a,h)
  if not a:return{"daemons":{}}
  m=time.time();e={k:{"updated_ts":v.get("updated_ts"),"positions":list(v.get("positions")or())}for k,v in a.items()if Z0(v,dict)and(m-float(v.get("updated_ts")or.0))<=max_age_sec};return{"daemons":e}
 except Exception:return{"daemons":{}}
def publish_global_positions_shm(daemon_name,positions):
 g=_global_positions_shm_path();a=str(g);h=None
 try:
  b=str(g.parent)
  if b not in _SHM_CREATED_DIRS:g.parent.mkdir(parents=True,exist_ok=True);_SHM_CREATED_DIRS.add(b)
  j=read_global_positions_shm(max_age_sec=6e2);d=dict(j.get("daemons")or{});e=[]
  for p in positions:
   if not Z0(p,dict):continue
   e.append({"id":str(p.get("trade_id")or p.get("position_id")or""),"sleeve":str(p.get("sleeve")or""),"asset":str(p.get("asset")or p.get("asset_or_city")or"").upper(),"side":str(p.get("target_token")or p.get("side")or"").upper(),"strike":float(p.get("candle_open_spot")or(p.get("extra")or{}).get("strike")or.0),"expiry_ts":float(p.get("candle_expiry_ts")or p.get("close_ts")or.0),"notional_usd":float(p.get("notional_usd")or p.get("entry_eff_px_t1000")or.0)})
  i=round(time.time(),3);d[str(daemon_name)]={"updated_ts":i,"positions":e};f={"updated_at_ts":i,"daemons":d};h=g.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
  if _orjson is not None:h.write_bytes(_orjson.dumps(f))
  else:h.write_text(json.dumps(f,separators=(",",":")),encoding="utf-8")
  os.replace(h,a)
  try:
   k=os.stat(a);c={l:{"updated_ts":m.get("updated_ts"),"positions":list(m.get("positions")or())}for l,m in d.items()if Z0(m,dict)}
   with _SHM_CACHE_LOCK:_SHM_READ_CACHE[a]=(k.st_mtime_ns,k.st_size,c,id(_orjson))
  except OSError:
   with _SHM_CACHE_LOCK:_SHM_READ_CACHE.pop(a,None)
  return True
 except Exception:
  if h is not None:
   try:h.unlink(missing_ok=True)
   except Exception:pass
  return False
_CORRIDOR_SIDES=frozenset(("UP","DOWN","YES","NO"))
def _precompute_pos_tuples(active_global_positions):
 if not active_global_positions:return[]
 b=[]
 for a in active_global_positions:b.append((str(a.get("asset")or"").upper(),float(a.get("expiry_ts")or.0),str(a.get("side")or"").upper(),float(a.get("strike")or.0)))
 return b
def _compute_capital_efficiency_utility_fast(candidate,pos_tuples):
 m=float(candidate.get("net_edge")or.0);o=max(.05,float(candidate.get("ask_vwap")or.5));q=float(candidate.get("p_model")or(o+m));r=max(15.,float(candidate.get("tte_sec")or 3600.));j=max(.08,min(24.,r/3600.));b=(m/o)/j;f=max(.0,1.-q);k=.08*(f*f);c=.0;a=.0
 if pos_tuples:
  i=str(candidate.get("asset")or"").upper()
  if i:
   e=str(candidate.get("side")or"").upper();l=float(candidate.get("expiry_ts")or.0);d=float(candidate.get("strike")or.0);g=e in _CORRIDOR_SIDES
   for p,t,n,h in pos_tuples:
    if p!=i:continue
    if l>.0 and t>.0 and abs(l-t)<=9e2:
     if n==e and g:c+=.12
     elif(d>.0 and h>.0 and((n=="UP"and e=="DOWN"and h<d)or(n=="DOWN"and e=="UP"and d<h))):a+=.25
 s=b-k-c+a;return(round(b,4),round(s,4),round(j,3),round(c,4),round(a,4))
def compute_capital_efficiency_utility(candidate,active_global_positions=None):d,e,c,b,a=_compute_capital_efficiency_utility_fast(candidate,_precompute_pos_tuples(active_global_positions));return{"ev_per_dollar_hour":d,"utility_score":e,"lock_hours":c,"corr_penalty":b,"corridor_completion_bonus":a}
def rank_opportunities_capital_auction(opportunities,active_global_positions=None,active_positions=None):
 b=active_global_positions if active_global_positions is not None else active_positions;c=_precompute_pos_tuples(b);a=[]
 for h in opportunities:
  d=h.copy();f,g,_,_,e=_compute_capital_efficiency_utility_fast(d,c);d["ev_per_dollar_hour"]=f;d["utility_score"]=g
  if e>.0:d["synthetic_corridor_completion"]=True
  a.append(d)
 a.sort(key=lambda x:(-float(x.get("utility_score",.0)),-float(x.get("net_edge",.0))));return a
def infer_polymarket_tick_size(price_hint):
 a=float(price_hint or.0)
 if(.0<a<.04)or a>=.96:return.001
 return.01
def compute_capital_velocity_ev(net_edge_per_share,expected_hold_seconds=3e2,*,fill_prob=1.,early_recycle_factor=1.,net_cost_per_share=1.):b=max(.05,float(net_cost_per_share or 1.));a=max(10.,float(expected_hold_seconds or 3e2)*max(.1,float(early_recycle_factor or 1.)));c=max(.01,min(1.,float(fill_prob if fill_prob is not None else 1.)));return(float(net_edge_per_share or.0)/b)*c/a
def compute_smart_maker_bid(best_bid,best_ask,max_cap_px=None,min_floor_px=.001,obi_l1=.0,tick_size=None,*,max_ceiling=None,max_bid_px=None,min_floor=None):
 def a(v,dflt=.0):return float(v)if(Z0(v,(int,float))and not Z0(v,bool)and math.isfinite(v))else dflt
 d=a(max_cap_px if max_cap_px is not None else(max_ceiling if max_ceiling is not None else(max_bid_px if max_bid_px is not None else.99)),.99);i=a(min_floor if min_floor is not None else min_floor_px,.001);n=a(best_ask,.0);o=a(best_bid,.0);m=a(obi_l1,.0);l=a(tick_size,.0);k=n if n>.0 else d;b=l if l>.0 else infer_polymarket_tick_size(k);e=3 if b<.009 else 2;c=(n-b)if n>b else d;h=min(d,c);f=round(math.floor((h+1e-9)/b)*b,e)
 if f<i-1e-9 or f<=.0:return None,False
 if o>.0:
  g=(n-o)if n>o else.0;j=round(o+b,e)
  if g>=(2.*b-1e-9)and j<=f+1e-9:return min(f,j),True
  if o<=f+1e-9:
   if.0<g<=(b+1e-9)and m<-.35:return None,False
   return round(min(f,o),e),False
 return f,True
def _walk_bid_levels_net(bids,target_shares,fee_rate=.0,fee_exp=1.):
 e=[];a=.0
 for r in bids or():
  if not Z0(r,dict):continue
  try:i=float(r.get("price")or.0);j=float(r.get("size")or.0)
  except(TypeError,ValueError):continue
  if i>.0 and j>.0:e.append((i,j));a+=j
 if not e or target_shares<=.0 or a+1e-9<target_shares:return False,.0,.0,.0,a
 e.sort(key=lambda x:-x[0]);h=float(target_shares);b=.0;d=.0;c=e[0][0]
 for i,j in e:
  f=min(h,j)
  if f<=.0:break
  g=compute_category_taker_fee_per_share(i,fee_rate=fee_rate,fee_exponent=fee_exp);b+=f*i;d+=f*max(.0,i-g);c=i;h-=f
  if h<=1e-7:break
 if h>1e-5:return False,.0,.0,.0,a
 return True,b/target_shares,d/target_shares,c,a
def walk_dual_leg_overround_bids(bids_a,bids_b,target_shares,fee_rate_a=.0,fee_exp_a=1.,fee_rate_b=.0,fee_exp_b=1.,min_depth_mult=1.25):l=float(target_shares or.0);j,f,h,a,c=_walk_bid_levels_net(bids_a,l,fee_rate_a,fee_exp_a);k,g,i,b,d=_walk_bid_levels_net(bids_b,l,fee_rate_b,fee_exp_b);e=j and k and c>=l*min_depth_mult and d>=l*min_depth_mult;return{"fillable":bool(e and a>.0 and b>.0),"gross_sum_per_share":round(f+g,6),"net_sum_per_share":round(h+i,6),"min_px_a":round(a,4),"min_px_b":round(b,4),"depth_a":round(c,4),"depth_b":round(d,4)}
def evaluate_guarded_complement_merge(*,rem_shares,opp_ask,opp_ask_size=.0,opp_ask_size_l1=None,curr_maker_tp_px=None,fee_rate=.07,fee_exponent=1.,min_net_proceeds_ps=.982,max_opp_ask=.015,min_marketable_usd=1.):
 if opp_ask_size_l1 is not None and opp_ask_size<=.0:opp_ask_size=float(opp_ask_size_l1)
 if curr_maker_tp_px is not None:min_net_proceeds_ps=max(float(min_net_proceeds_ps),float(curr_maker_tp_px)+.002)
 k=float(rem_shares or.0);h=float(opp_ask or.0)
 if k<5. or not(.001<=h<=float(max_opp_ask)):return{"approved":False,"reason":"OUT_OF_OPP_PRICE_BAND_OR_SUB_LOT"}
 e=math.ceil((float(min_marketable_usd)/h)*1e2)/1e2;a=max(k,e);b=max(.0,round(a-k,4))
 if opp_ask_size>.0 and float(opp_ask_size)+1e-6<a:return{"approved":False,"reason":"INSUFFICIENT_OPP_ASK_DEPTH","req_opp_shares":a}
 j=compute_category_taker_fee_per_share(h,fee_rate=fee_rate,fee_exponent=fee_exponent);d=a*(h+j);f=k*1.;g=f-d;c=g/k;i=infer_polymarket_tick_size(h)
 if c<float(min_net_proceeds_ps):return{"approved":False,"reason":"OVERBUY_DILUTION_BELOW_MAKER_98_HURDLE","net_proceeds_ps":round(c,5),"req_opp_shares":round(a,2),"excess_unmerged_shares":b}
 return{"approved":True,"opp_ask":round(h,4),"tick_size":f"{i:.3f}"if i<.009 else f"{i:.2f}","req_opp_shares":round(a,2),"merge_pairs":round(k,2),"excess_unmerged_shares":b,"total_opp_cost_usd":round(d,4),"net_proceeds_ps":round(c,5),"atomic_sequence":("FAK_BUY_OPP","CONFIRM_OPP_FILL","CANCEL_RESTING_MAKER_TP","MERGE_CTF_POSITIONS")}
def evaluate_d1_15m_to_5m_corridor_conversion(pos_15m,snap_5m,*,now_ts=None,fee_rate=.07,fee_exponent=1.,max_total_box_cost=.975,min_corridor_bps=1.5):
 if not Z0(pos_15m,dict)or not Z0(snap_5m,dict):return{"eligible":False,"reason":"MISSING_5M_SNAPSHOT"}
 l=str(pos_15m.get("target_token")or"").upper()
 if l not in("UP","DOWN"):return{"eligible":False,"reason":"INVALID_SIDE"}
 d=float(pos_15m.get("remaining_shares")or.0);f=float(pos_15m.get("entry_price")or.0);k=float(pos_15m.get("fee_usd")or.0);i=float(pos_15m.get("candle_open_spot")or.0);m=float(pos_15m.get("candle_expiry_ts")or.0);o=float(now_ts)if now_ts is not None else.0
 if o>.0 and m>.0 and not(15.<=(m-o)<=295.):return{"eligible":False,"reason":"OUTSIDE_FINAL_5M_WINDOW"}
 if d<5. or f<=.0 or i<=.0:return{"eligible":False,"reason":"INVALID_15M_POSITION"}
 r=float(snap_5m.get("authoritative_chainlink_open")or snap_5m.get("finalized_open")or snap_5m.get("finalized_15m_open")or.0)
 if r<=.0:return{"eligible":False,"reason":"MISSING_5M_STRIKE"}
 if l=="UP":b=((r-i)/i)*1e4;e="DOWN"
 else:b=((i-r)/i)*1e4;e="UP"
 if b<float(min_corridor_bps):return{"eligible":False,"reason":"NO_DOMINANCE_CORRIDOR","corridor_bps":round(b,2)}
 q=snap_5m.get(e)or{};g=float(q.get("best_ask")or 1.);n=float(q.get("ask_size_l1")or.0);p=str(q.get("token_id")or"");s=str(snap_5m.get("market_id")or"")
 if not(.01<=g<=.9)or n<d*1.15 or(d*g)<1. or not p:return{"eligible":False,"reason":"INSUFFICIENT_5M_LIQUIDITY_OR_TOKEN"}
 h=compute_category_taker_fee_per_share(g,fee_rate=fee_rate,fee_exponent=fee_exponent);j=f+k/max(d,1e-6);a=j+g+h
 if a>float(max_total_box_cost):return{"eligible":False,"reason":"BOX_COST_EXCEEDS_CEILING","total_box_cost_ps":round(a,4),"corridor_bps":round(b,2)}
 c=1.-a;return{"eligible":True,"market_id_5m":s,"token_id_5m":p,"opp_side_5m":e,"shares":round(d,2),"ask_5m":round(g,4),"fee_5m_ps":round(h,5),"k_15":i,"k_5":r,"corridor_bps":round(b,2),"total_box_cost_ps":round(a,4),"locked_floor_ps":round(c,4),"locked_floor_pnl_usd":round(d*c,2),"corridor_jackpot_pnl_usd":round(d*(2.-a),2)}
def rank_microbatch_shock_tournament(shocks,active_positions=None):
 if len(shocks)<=1:return list(shocks)
 a=_precompute_pos_tuples(active_positions)
 def b(s):
  w=str(s.get("shock_direction")or"BUY").upper();v="UP"if w in("BUY","UP")else"DOWN";q=(s.get("pre_shock_features_t0")or{}).get(v)or{};j=float(q.get("best_ask")or q.get("vwap_$25")or q.get("effective_price_$25")or.7);j=max(.05,min(.95,j));m=abs(float(s.get("candle_distance_pct")or.0));x=max(30.,float(s.get("seconds_to_expiry")or 3e2));d=str(s.get("asset")or"BTC").upper();g=float(s.get("candle_sigma")or.0);z=str(s.get("horizon")or"").lower();u=(g*(2. if"15m"in z else(math.sqrt(12.)if z in("5m","5min","300s")or"-5m"in z else 1.))if g>.0 else(.005 if d=="BTC"else(.0068 if d=="ETH"else.009)));n=max(.00025,u*math.sqrt(x/3600.));y=min(1.,abs(float(s.get("shock_ofi")if s.get("shock_ofi")is not None else.85)));p=(m/1e2)/n+.35*y;i=.5*(1.+math.erf(p*_INV_SQRT2));e=compute_category_taker_fee_per_share(j,.07,1.);f=i*.98+(1.-i)*.36;c=(f-j-e)/(j+e);r=float(q.get("age_ask_ms")if q.get("age_ask_ms")is not None else 3e2);t=1.15 if r>=250. else 1.;h=.015 if d=="BTC"else(.008 if d=="ETH"else.0);o=c*t+h
  if a:_,_,_,l,k=_compute_capital_efficiency_utility_fast({"asset":d,"side":v,"expiry_ts":s.get("candle_expiry_ts")or s.get("expiry_ts")or.0,"strike":s.get("candle_open_spot")or.0,"net_edge":max(.0,f-j-e),"ask_vwap":j,"p_model":i,"tte_sec":x},a);o+=k-l
  return round(o,6),p
 return sorted(shocks,key=b,reverse=True)
_V7_SHEDDING_PRIMITIVES=None
def _import_v7_shedding_primitives():
 global _V7_SHEDDING_PRIMITIVES
 if _V7_SHEDDING_PRIMITIVES is not None:return _V7_SHEDDING_PRIMITIVES
 try:from polymarket_research.v7_ms_shedding_engine import(BudgetCooldownShedder as b,PreSignDeadOpportunityShedder as a,is_kmia_quarantined as c)
 except ImportError:from src.polymarket_research.v7_ms_shedding_engine import(BudgetCooldownShedder as b,PreSignDeadOpportunityShedder as a,is_kmia_quarantined as c)
 _V7_SHEDDING_PRIMITIVES=(a,b,c);return _V7_SHEDDING_PRIMITIVES
def fast_evaluate_pre_sign_net_alpha_gate(opportunity,*,book_a=None,book_b=None,shedder=None,budget_shedder=None,free_cash_usd=None,min_shares=5.,max_box_cost_net=.992):
 e=time.perf_counter_ns();d,_,h=_import_v7_shedding_primitives()
 if not Z0(opportunity,dict):return{"pass":False,"reason":"INVALID_OPPORTUNITY","decision_us":round((time.perf_counter_ns()-e)/1e3,3),"est_total_cost":.0,"est_net_edge_bps":.0}
 if h(opportunity):return{"pass":False,"reason":"D001_KMIA_DISPUTED_QUARANTINE","decision_us":round((time.perf_counter_ns()-e)/1e3,3),"est_total_cost":.0,"est_net_edge_bps":.0}
 c=str(opportunity.get("dedupe_key")or opportunity.get("box_id")or opportunity.get("market_id")or"").strip()
 if budget_shedder is not None and c:
  a=budget_shedder.should_shed(c,free_cash_usd=free_cash_usd)
  if a:return{"pass":False,"reason":a,"decision_us":round((time.perf_counter_ns()-e)/1e3,3),"est_total_cost":.0,"est_net_edge_bps":.0}
 b=shedder if shedder is not None else d();l=str(opportunity.get("mode")or opportunity.get("route")or"").strip().upper()
 if l in("SINGLE_LEG_MAKER","MAKER_ANCHOR","BOND1","S1","S2")or(opportunity.get("anchor_bid_px")is not None and opportunity.get("max_anchor_bid_px")is not None):k=b.evaluate_single_leg_maker(book_a,book_b,anchor_bid_px=float(opportunity.get("anchor_bid_px")or opportunity.get("price")or.0),max_anchor_bid_px=float(opportunity.get("max_anchor_bid_px")or opportunity.get("max_price")or.99),max_opp_bid_px=(float(opportunity["max_opp_bid_px"])if opportunity.get("max_opp_bid_px")is not None else None),min_shares=float(opportunity.get("min_shares")or min_shares),max_book_age_ms=(float(opportunity["max_book_age_ms"])if opportunity.get("max_book_age_ms")is not None else None),market_meta=opportunity)
 else:i=float(opportunity.get("fee_rate_a")or opportunity.get("fee_rate")or.0);j=float(opportunity.get("fee_rate_b")or opportunity.get("fee_rate")or.0);f=float(opportunity.get("fee_exponent_a")or opportunity.get("fee_exponent")or 1.);g=float(opportunity.get("fee_exponent_b")or opportunity.get("fee_exponent")or 1.);k=b.evaluate_two_leg_box(book_a,book_b,max_box_cost_net=float(opportunity.get("max_box_cost_net")or max_box_cost_net),min_shares=float(opportunity.get("min_shares")or min_shares),fee_rate_a=i,fee_rate_b=j,fee_exponent_a=f,fee_exponent_b=g,max_book_age_ms=(float(opportunity["max_book_age_ms"])if opportunity.get("max_book_age_ms")is not None else None),market_meta=opportunity)
 return{"pass":not bool(k.shed),"reason":str(k.reason),"decision_us":round((time.perf_counter_ns()-e)/1e3,3),"est_total_cost":round(float(k.est_total_cost),6),"est_net_edge_bps":round(float(k.est_net_edge_bps),3)}
def rank_microbatch_with_ms_shedding(opportunities,*,free_cash_usd=None,books_by_token=None,shedder=None,budget_shedder=None,min_shares=5.,max_box_cost_net=.992):
 v=time.perf_counter_ns();d,_,_=_import_v7_shedding_primitives();e=shedder if shedder is not None else d();u=books_by_token or{};i=[];a={}
 for c in opportunities or[]:
  if not Z0(c,dict):continue
  w=str(c.get("token_a")or c.get("token_id")or c.get("up_token_id")or"");y=str(c.get("token_b")or c.get("opp_token_id")or c.get("down_token_id")or"");s=c.get("book_a")if c.get("book_a")is not None else u.get(w);t=c.get("book_b")if c.get("book_b")is not None else u.get(y)
  if s is not None or t is not None:
   r=fast_evaluate_pre_sign_net_alpha_gate(c,book_a=s,book_b=t,shedder=e,budget_shedder=budget_shedder,free_cash_usd=free_cash_usd,min_shares=min_shares,max_box_cost_net=max_box_cost_net)
   if not r["pass"]:q=r["reason"];a[q]=a.get(q,0)+1;continue
   b=dict(c);b["_ms_gate"]=r
  else:
   f,_,l=_import_v7_shedding_primitives()
   if l(c):a["D001_KMIA_DISPUTED_QUARANTINE"]=a.get("D001_KMIA_DISPUTED_QUARANTINE",0)+1;continue
   p=str(c.get("dedupe_key")or c.get("box_id")or c.get("market_id")or"").strip()
   if budget_shedder is not None and p:
    z=budget_shedder.should_shed(p,free_cash_usd=free_cash_usd)
    if z:a[z]=a.get(z,0)+1;continue
   b=dict(c)
  j=float((b.get("_ms_gate")or{}).get("est_net_edge_bps")or.0);o=float(b.get("net_edge_bps")or j or.0);m=max(.01,float(b.get("hold_hours")or b.get("tte_hours")or 1.));h=float(b.get("maker_rebate_bps")or.0);n=max(.05,float((b.get("_ms_gate")or{}).get("est_total_cost")or 1.));k=float(b.get("capital_velocity_ev")or compute_capital_velocity_ev(net_edge_per_share=(o+h)/1e4,expected_hold_seconds=m*3600.,fill_prob=float(b.get("fill_prob")or 1.),net_cost_per_share=n));b["_v7_rank_score"]=k;i.append(b)
 i.sort(key=lambda x:(float(x.get("_v7_rank_score")or.0),float((x.get("_ms_gate")or{}).get("est_net_edge_bps")or.0)),reverse=True);g=round((time.perf_counter_ns()-v)/1e3,3);return i,{"scanned":len(opportunities or[]),"kept":len(i),"shed_total":len(opportunities or[])-len(i),"shed_reasons":a,"eval_us":g}
# ======================================================================================
# [05/16] MODULE: src/polymarket_research/weather_metar_engine.py
# PURPOSE: Option #1: 68-City Aviation METAR/SPECI + TAF Prior + 10s Sync Poll + W3 Weather Slate Arb
# ======================================================================================

Z0=isinstance;Z1=getattr;Z5=Exception;Z6=ValueError
import json;import logging;import math;import re;import time;import urllib.parse;import urllib.request;from dataclasses import dataclass,field;from datetime import date,datetime,timedelta,timezone;from typing import Any,Dict,List,Optional,Tuple;from src.polymarket_research.riskless_protocol_v2_expansion import safe_zoneinfo as ZoneInfo;logger=logging.getLogger("WeatherMetarEngine");GAMMA_API_URL="https://gamma-api.polymarket.com";CLOB_API_URL="https://clob.polymarket.com";AWC_METAR_URL="https://aviationweather.gov/api/data/metar";AWC_STATION_URL="https://aviationweather.gov/api/data/stationinfo";IEM_ASOS_URL="https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py";OPEN_METEO_ENSEMBLE_URL="https://ensemble-api.open-meteo.com/v1/ensemble";OPEN_METEO_FORECAST_URL="https://api.open-meteo.com/v1/forecast";OPEN_METEO_HIST_FORECAST_URL="https://historical-forecast-api.open-meteo.com/v1/forecast";STATION_CATALOG={"RJTT":(35.5523,139.7798,"Asia/Tokyo","Tokyo"),"EGLC":(51.5053,.0553,"Europe/London","London"),"ZSPD":(31.1434,121.8052,"Asia/Shanghai","Shanghai"),"ZSQD":(36.3667,120.0944,"Asia/Shanghai","Qingdao"),"WMKK":(2.7456,101.7099,"Asia/Kuala_Lumpur","Kuala Lumpur"),"RCSS":(25.0694,121.5525,"Asia/Taipei","Taipei"),"EDDM":(48.3538,11.7861,"Europe/Berlin","Munich"),"LFPB":(48.9694,2.4414,"Europe/Paris","Paris"),"ZUUU":(30.5785,103.9471,"Asia/Shanghai","Chengdu"),"SBGR":(-23.4356,-46.4731,"America/Sao_Paulo","Sao Paulo"),"LEMD":(40.4719,-3.5626,"Europe/Madrid","Madrid"),"ZHHH":(30.7838,114.2081,"Asia/Shanghai","Wuhan"),"EHAM":(52.3086,4.7639,"Europe/Amsterdam","Amsterdam"),"EPWA":(52.1657,20.9671,"Europe/Warsaw","Warsaw"),"WSSS":(1.3502,103.994,"Asia/Singapore","Singapore"),"ZBAA":(40.0801,116.5846,"Asia/Shanghai","Beijing"),"ZUCK":(29.7192,106.6417,"Asia/Shanghai","Chongqing"),"LTFM":(41.2753,28.7519,"Europe/Istanbul","Istanbul"),"KMIA":(25.7959,-80.287,"America/New_York","Miami"),"OPKC":(24.9065,67.1608,"Asia/Karachi","Karachi"),"KLGA":(40.7769,-73.874,"America/New_York","NYC"),"RKSI":(37.4602,126.4407,"Asia/Seoul","Seoul"),"LLBG":(32.0114,34.8867,"Asia/Jerusalem","Tel Aviv"),"ZGGG":(23.3924,113.2988,"Asia/Shanghai","Guangzhou"),"OEJN":(21.6796,39.1565,"Asia/Riyadh","Jeddah"),"VILK":(26.7606,80.8893,"Asia/Kolkata","Lucknow"),"ZGSZ":(22.6393,113.8107,"Asia/Shanghai","Shenzhen"),"LIMC":(45.6306,8.7281,"Europe/Rome","Milan"),"RKPK":(35.1795,128.9382,"Asia/Seoul","Busan"),"LTAC":(40.1281,32.9951,"Europe/Istanbul","Ankara"),"SAEZ":(-34.8222,-58.5358,"America/Argentina/Buenos_Aires","Buenos Aires"),"KSEA":(47.4502,-122.3088,"America/Los_Angeles","Seattle"),"KDAL":(32.8471,-96.8518,"America/Chicago","Dallas"),"NZWN":(-41.3272,174.8053,"Pacific/Auckland","Wellington"),"KSFO":(37.6213,-122.379,"America/Los_Angeles","San Francisco"),"KORD":(41.9742,-87.9073,"America/Chicago","Chicago"),"MMMX":(19.4363,-99.0721,"America/Mexico_City","Mexico City"),"CYYZ":(43.6777,-79.6248,"America/Toronto","Toronto"),"RPLL":(14.5086,121.0194,"Asia/Manila","Manila"),"EFHK":(60.3172,24.9633,"Europe/Helsinki","Helsinki"),"KATL":(33.6407,-84.4277,"America/New_York","Atlanta"),"KHOU":(29.6454,-95.2789,"America/Chicago","Houston"),"KDEN":(39.8561,-104.6737,"America/Denver","Denver"),"UUWW":(55.5915,37.2615,"Europe/Moscow","Moscow"),"MPMG":(8.9733,-79.5556,"America/Panama","Panama City"),"KAUS":(30.1945,-97.6699,"America/Chicago","Austin"),"KLAX":(33.9425,-118.4081,"America/Los_Angeles","Los Angeles"),"FACT":(-33.9648,18.6017,"Africa/Johannesburg","Cape Town"),"HKO":(22.3019,114.1742,"Asia/Hong_Kong","Hong Kong"),"ZSJN":(36.8572,117.216,"Asia/Shanghai","Jinan"),"ZHCC":(34.5197,113.8408,"Asia/Shanghai","Zhengzhou")};HKO_1MIN_CSV_URL="https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_1min_temperature.csv";HKO_MAXMIN_CSV_URL="https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_since_midnight_maxmin.csv";HKO_RHRREAD_URL="https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en";_T_REMARK_RE=re.compile(r"(?:^|\s)T([01])(\d{3})(?:\d{4}|////)(?=\s|$)");_BODY_TEMP_RE=re.compile(r"(?:^|\s)(M?\d{2})/(?:M?\d{2}|//)(?=\s|$)");_METAR_TS_RE=re.compile(r"\b(\d{2})(\d{2})(\d{2})Z\b");_SYNOPTIC_6H_MAX_RE=re.compile(r"(?:^|\s)1([01])(\d{3})(?=\s|$)");_SYNOPTIC_6H_MIN_RE=re.compile(r"(?:^|\s)2([01])(\d{3})(?=\s|$)");_SYNOPTIC_24H_EXT_RE=re.compile(r"(?:^|\s)4([01])(\d{3})([01])(\d{3})(?=\s|$)");_ASOS_AO_RE=re.compile(r"\bAO[12]\b")
def _build_us_asos_valid_tenths_int():
 d=set()
 for b in range(-130,165):a=((b-32)*50.)/9.;c=int(math.floor(a+.5+1e-12))if a>=.0 else-int(math.floor(-a+.5+1e-12));d.add(c)
 return frozenset(d)
US_ASOS_VALID_TENTHS_INT=_build_us_asos_valid_tenths_int();_CONVECTIVE_WX_RE=re.compile(r"(?:^|\s)(?:[-+]|VC)?(?:TS|SH|RA|DZ|SN|SG|PL|GR|GS)(?:TS|SH|RA|DZ|SN|SG|PL|GR|GS)*\b" r"|(?:FEW|SCT|BKN|OVC)\d{3}(?:CB|TCU)\b" r"|\b(?:CB|TCU|RAB\d{2,4}|TSB\d{2,4}|P\d{4})\b");_AWC_ICAO_RE=re.compile(r"aviationweather\.gov/api/data/metar\?ids=([A-Z0-9]{4})",re.IGNORECASE);_NOAA_ICAO_RE=re.compile(r"weather\.gov/wrh/timeseries\?site=([A-Z0-9]{4})",re.IGNORECASE);_PAREN_ICAO_RE=re.compile(r"\(([A-Z]{4})\)");_SERIES_TO_ICAO={"tokyo-daily-weather":"RJTT","tokyo-daily-lowest-temperature":"RJTT","london-daily-weather":"EGLC","london-daily-lowest-temperature":"EGLC","shanghai-daily-weather":"ZSPD","shanghai-daily-lowest-temperature":"ZSPD","chengdu-daily-weather":"ZUUU","chengdu-daily-lowest-temperature":"ZUUU","beijing-daily-weather":"ZBAA","beijing-daily-lowest-temperature":"ZBAA","wuhan-daily-weather":"ZHHH","wuhan-daily-lowest-temperature":"ZHHH","chongqing-daily-weather":"ZUCK","chongqing-daily-lowest-temperature":"ZUCK","guangzhou-daily-weather":"ZGGG","guangzhou-daily-lowest-temperature":"ZGGG","shenzhen-daily-weather":"ZGSZ","shenzhen-daily-lowest-temperature":"ZGSZ","qingdao-daily-weather":"ZSQD","qingdao-daily-lowest-temperature":"ZSQD","paris-daily-weather":"LFPB","paris-daily-lowest-temperature":"LFPB","munich-daily-weather":"EDDM","munich-daily-lowest-temperature":"EDDM","miami-daily-weather":"KMIA","miami-daily-lowest-temperature":"KMIA","nyc-daily-weather":"KLGA","nyc-daily-lowest-temperature":"KLGA","houston-daily-weather":"KHOU","houston-daily-lowest-temperature":"KHOU","austin-daily-weather":"KAUS","austin-daily-lowest-temperature":"KAUS","los-angeles-daily-weather":"KLAX","los-angeles-daily-lowest-temperature":"KLAX","seoul-daily-weather":"RKSI","seoul-daily-lowest-temperature":"RKSI","busan-daily-weather":"RKPK","busan-daily-lowest-temperature":"RKPK","chicago-daily-weather":"KORD","chicago-daily-lowest-temperature":"KORD","seattle-daily-weather":"KSEA","seattle-daily-lowest-temperature":"KSEA","dallas-daily-weather":"KDAL","dallas-daily-lowest-temperature":"KDAL","madrid-daily-weather":"LEMD","madrid-daily-lowest-temperature":"LEMD","amsterdam-daily-weather":"EHAM","amsterdam-daily-lowest-temperature":"EHAM","taipei-daily-weather":"RCSS","taipei-daily-lowest-temperature":"RCSS","singapore-daily-weather":"WSSS","singapore-daily-lowest-temperature":"WSSS","hong-kong-daily-weather":"HKO","hong-kong-daily-lowest-temperature":"HKO","wellington-daily-weather":"NZWN","wellington-daily-lowest-temperature":"NZWN","warsaw-daily-weather":"EPWA","warsaw-daily-lowest-temperature":"EPWA","buenos-aires-daily-weather":"SAEZ","buenos-aires-daily-lowest-temperature":"SAEZ","helsinki-daily-weather":"EFHK","helsinki-daily-lowest-temperature":"EFHK","denver-daily-weather":"KDEN","denver-daily-lowest-temperature":"KDEN","toronto-daily-weather":"CYYZ","toronto-daily-lowest-temperature":"CYYZ","mexico-city-daily-weather":"MMMX","mexico-city-daily-lowest-temperature":"MMMX","tel-aviv-daily-weather":"LLBG","tel-aviv-daily-lowest-temperature":"LLBG","istanbul-daily-weather":"LTFM","istanbul-daily-lowest-temperature":"LTFM","sao-paulo-daily-weather":"SBGR","sao-paulo-daily-lowest-temperature":"SBGR","manila-daily-weather":"RPLL","manila-daily-lowest-temperature":"RPLL","atlanta-daily-weather":"KATL","atlanta-daily-lowest-temperature":"KATL","san-francisco-daily-weather":"KSFO","san-francisco-daily-lowest-temperature":"KSFO","panama-daily-weather":"MPMG","panama-daily-lowest-temperature":"MPMG","milan-daily-weather":"LIMC","milan-daily-lowest-temperature":"LIMC","lucknow-daily-weather":"VILK","lucknow-daily-lowest-temperature":"VILK","karachi-daily-weather":"OPKC","karachi-daily-lowest-temperature":"OPKC","jeddah-daily-weather":"OEJN","jeddah-daily-lowest-temperature":"OEJN","ankara-daily-weather":"LTAC","ankara-daily-lowest-temperature":"LTAC","kuala-lumpur-daily-weather":"WMKK","kuala-lumpur-daily-lowest-temperature":"WMKK","moscow-daily-weather":"UUWW","moscow-daily-lowest-temperature":"UUWW","cape-town-daily-weather":"FACT","cape-town-daily-lowest-temperature":"FACT","jinan-daily-weather":"ZSJN","jinan-daily-lowest-temperature":"ZSJN","zhengzhou-daily-weather":"ZHCC","zhengzhou-daily-lowest-temperature":"ZHCC"};HIGH_VOLUME_WEATHER_SERIES=("hong-kong-daily-weather","hong-kong-daily-lowest-temperature","atlanta-daily-weather","atlanta-daily-lowest-temperature","san-francisco-daily-weather","san-francisco-daily-lowest-temperature","seattle-daily-weather","seattle-daily-lowest-temperature","amsterdam-daily-weather","amsterdam-daily-lowest-temperature","panama-daily-weather","manila-daily-weather","mexico-city-daily-weather","munich-daily-weather","milan-daily-weather","istanbul-daily-weather","lucknow-daily-weather","tel-aviv-daily-weather","karachi-daily-weather","sao-paulo-daily-weather","jeddah-daily-weather","ankara-daily-weather","busan-daily-weather","cape-town-daily-weather","cape-town-daily-lowest-temperature","qingdao-daily-weather","kuala-lumpur-daily-weather","moscow-daily-weather","chengdu-daily-weather","beijing-daily-weather","seoul-daily-weather","seoul-daily-lowest-temperature","shanghai-daily-weather","shanghai-daily-lowest-temperature","tokyo-daily-weather","tokyo-daily-lowest-temperature","wuhan-daily-weather","chongqing-daily-weather","guangzhou-daily-weather","shenzhen-daily-weather","taipei-daily-weather","singapore-daily-weather","nyc-daily-weather","nyc-daily-lowest-temperature","chicago-daily-weather","chicago-daily-lowest-temperature","london-daily-weather","london-daily-lowest-temperature","miami-daily-weather","miami-daily-lowest-temperature","austin-daily-weather","austin-daily-lowest-temperature","los-angeles-daily-weather","los-angeles-daily-lowest-temperature","houston-daily-weather","houston-daily-lowest-temperature","dallas-daily-weather","dallas-daily-lowest-temperature","wellington-daily-weather","wellington-daily-lowest-temperature","warsaw-daily-weather","warsaw-daily-lowest-temperature","buenos-aires-daily-weather","helsinki-daily-weather","denver-daily-weather","denver-daily-lowest-temperature","toronto-daily-weather","toronto-daily-lowest-temperature","paris-daily-weather","paris-daily-lowest-temperature","madrid-daily-weather");_MONTH_MAP={"january":1,"jan":1,"february":2,"feb":2,"march":3,"mar":3,"april":4,"apr":4,"may":5,"june":6,"jun":6,"july":7,"jul":7,"august":8,"aug":8,"september":9,"sep":9,"sept":9,"october":10,"oct":10,"november":11,"nov":11,"december":12,"dec":12}
@dataclass
class WeatherBucket:
 market_id:str;condition_id:str;label:str;question:str;yes_token:str;no_token:str;unit:str;low_bound:float;high_bound:float;outcome_yes_resolved:Optional[int]=None;fee_rate:float=.0;fee_exponent:float=1.;neg_risk:Optional[bool]=None;rewards_min_size:float=.0;rewards_max_spread:float=.0;question_index:Optional[int]=None
 def contains_rounded(a,rounded_int):return a.low_bound<=rounded_int<=a.high_bound
@dataclass
class WeatherEventSpec:event_id:str;slug:str;series_slug:str;title:str;icao:str;city:str;lat:float;lon:float;tz_name:str;obs_date:date;metric:str;unit:str;fee_type:str;end_date_iso:str;buckets:List[WeatherBucket]=field(default_factory=list)
@dataclass
class MetarObservation:icao:str;utc_dt:datetime;local_dt:datetime;temp_c:float;has_t_remark:bool;raw_line:str;has_convective_precip:bool=False;is_corrected:bool=False;is_anomalous:bool=False;has_maintenance_indicator:bool=False;rmk_6h_max_c:Optional[float]=None;rmk_6h_min_c:Optional[float]=None;rmk_24h_max_c:Optional[float]=None;rmk_24h_min_c:Optional[float]=None
def round_half_up_polymarket(val):return int(math.floor(val+.5+1e-12))
def celsius_to_market_int(temp_c,unit):
 if unit.upper()=="F":a=temp_c*9./5.+32.;return round_half_up_polymarket(a)
 return round_half_up_polymarket(temp_c)
def parse_bucket_bounds(label):
 s=label.strip().replace("−","-").replace("–","-");d=re.search(r"°\s*([CF])",s,re.IGNORECASE)
 if not d:return None
 e=d.group(1).upper();a=s.lower()
 if"or below"in a or"or lower"in a or"or less"in a or"under"in a:
  m=re.search(r"(-?\d+)\s*°",s)
  if not m:return None
  return e,float("-inf"),float(int(m.group(1)))
 if"or higher"in a or"or above"in a or"or more"in a:
  m=re.search(r"(-?\d+)\s*°",s)
  if not m:return None
  return e,float(int(m.group(1))),float("inf")
 b=re.search(r"(-?\d+)\s*(?:°[CF])?\s*(?:-|to)\s*(-?\d+)\s*°",s,re.IGNORECASE)
 if b:g,f=int(b.group(1)),int(b.group(2));return e,float(min(g,f)),float(max(g,f))
 c=re.search(r"(-?\d+)\s*°",s)
 if c:v=float(int(c.group(1)));return e,v,v
 return None
def parse_metar_line(raw_line,icao,ref_utc,tz_name,explicit_utc_dt=None):
 A=raw_line.strip()
 if not A:return None
 k=A.upper();m=k.split()
 if not m:return None
 if"SPECI"in m[:3]:return None
 if icao.upper()not in m[:4]:return None
 D="COR"in m[:5];l=explicit_utc_dt
 if l is None:
  x=_METAR_TS_RE.search(k)
  if not x:return None
  F,J,G=int(x.group(1)),int(x.group(2)),int(x.group(3));h=[]
  for E in(-32,0,32):
   v=ref_utc+timedelta(days=E)
   try:I=datetime(v.year,v.month,F,J,G,tzinfo=timezone.utc);h.append(I)
   except Z6:continue
  if not h:return None
  l=min(h,key=lambda c:abs((c-ref_utc).total_seconds()))
 n="RMK"in k;s,b=k.split("RMK",1)if n else(k,k);w=_BODY_TEMP_RE.search(s);a=None
 if w:H=w.group(1);a=-float(int(H[1:]))if H.startswith("M")else float(int(H))
 o=icao.upper();d=False;u=_T_REMARK_RE.search(b)
 if u:
  g=(-1 if u.group(1)=="1"else 1)*int(u.group(2));p=g/10.;z=True
  if len(o)==4 and o.startswith("K")and g not in US_ASOS_VALID_TENTHS_INT:d=True
  if a is not None and abs(p-a)>.65:d=True
 else:
  if a is None:return None
  p=a;z=False
 i=None;j=None;e=None;f=None
 if n and _ASOS_AO_RE.search(b):
  if l.hour in(23,0,5,6,11,12,17,18):
   C=_SYNOPTIC_6H_MAX_RE.search(b)
   if C:i=(-1. if C.group(1)=="1"else 1.)*(int(C.group(2))/10.)
   B=_SYNOPTIC_6H_MIN_RE.search(b)
   if B:j=(-1. if B.group(1)=="1"else 1.)*(int(B.group(2))/10.)
  r=_SYNOPTIC_24H_EXT_RE.search(b)
  if r:e=(-1. if r.group(1)=="1"else 1.)*(int(r.group(2))/10.);f=(-1. if r.group(3)=="1"else 1.)*(int(r.group(4))/10.)
 y=l.astimezone(ZoneInfo(tz_name));q=bool(_CONVECTIVE_WX_RE.search(k));t=bool(n and("$"in b.split()or b.rstrip().endswith("$")));return MetarObservation(icao=o,utc_dt=l,local_dt=y,temp_c=p,has_t_remark=z,raw_line=A,has_convective_precip=q,is_corrected=D,is_anomalous=d,has_maintenance_indicator=t,rmk_6h_max_c=i,rmk_6h_min_c=j,rmk_24h_max_c=e,rmk_24h_min_c=f)
def has_metar_oracle_contradiction(obs_seq):
 if not obs_seq:return False
 for o in obs_seq:
  if bool(Z1(o,"is_anomalous",False))or bool(Z1(o,"has_maintenance_indicator",False)):return True
 for d in obs_seq:
  i=Z1(d,"utc_dt",None)
  if i is None:continue
  e=Z1(d,"rmk_6h_max_c",None);f=Z1(d,"rmk_6h_min_c",None);b=Z1(d,"rmk_24h_max_c",None);c=Z1(d,"rmk_24h_min_c",None)
  if e is None and f is None and b is None and c is None:continue
  for g in obs_seq:
   h=Z1(g,"utc_dt",None);a=Z1(g,"temp_c",None)
   if h is None or a is None:continue
   j=(i-h).total_seconds()
   if.0<=j<=21300.:
    if e is not None and float(a)>float(e)+.15:return True
    if f is not None and float(a)<float(f)-.15:return True
   if.0<=j<=85800.:
    if b is not None and float(a)>float(b)+.15:return True
    if c is not None and float(a)<float(c)-.15:return True
 return False
def parse_obs_date_from_event(title,desc,end_date_iso):
 b=re.search(r"\bon\s+(\d{1,2})\s+([A-Za-z]+)\s+'?(\d{2,4})\b",desc)
 if b:
  f=int(b.group(1));c=_MONTH_MAP.get(b.group(2).lower());e=int(b.group(3))
  if e<100:e+=2000
  if c:
   try:return date(e,c,f)
   except Z6:pass
 d=2026
 if end_date_iso:
  try:d=datetime.fromisoformat(end_date_iso.replace("Z","+00:00")).year
  except Z5:pass
 a=re.search(r"\bon\s+([A-Za-z]+)\s+(\d{1,2})(?:,?\s*(\d{4}))?",title)
 if a:
  c=_MONTH_MAP.get(a.group(1).lower());f=int(a.group(2));e=int(a.group(3))if a.group(3)else d
  if c:
   try:return date(e,c,f)
   except Z6:pass
 return None
def parse_weather_event(ev,allow_historical_same_station=False,series_slug_hint=""):
 y=str(ev.get("title")or"");K=y.lower()
 if"highest temperature in"in K:A="HIGH"
 elif"lowest temperature in"in K:A="LOW"
 else:return None
 v=ev.get("markets")or[]
 if len(v)<4:return None
 h=ev.get("series")or[];r=str(h[0].get("slug")if h else(ev.get("seriesSlug")or series_slug_hint or""));e=str(v[0].get("description")or ev.get("description")or"");f=None;z=_AWC_ICAO_RE.search(e)
 if z and"SPECI"in e:f=z.group(1).upper()
 elif"weather.gov.hk"in e.lower()and"hong kong observatory"in e.lower():f="HKO"
 elif"routine (metar)"in e.lower()or"speci"in e.lower():
  d=_PAREN_ICAO_RE.search(e)
  if d and d.group(1).upper()in STATION_CATALOG:f=d.group(1).upper()
 elif allow_historical_same_station:
  q=_NOAA_ICAO_RE.search(e);x=_PAREN_ICAO_RE.search(e)
  if q and q.group(1).upper()in STATION_CATALOG:f=q.group(1).upper()
  elif x and x.group(1).upper()in STATION_CATALOG:f=x.group(1).upper()
  elif r in _SERIES_TO_ICAO:f=_SERIES_TO_ICAO[r]
 if not f or f not in STATION_CATALOG:return None
 I,J,D,G=STATION_CATALOG[f];u=str(ev.get("endDate")or v[0].get("endDate")or"");o=parse_obs_date_from_event(y,e,u)
 if o is None:return None
 n=str(v[0].get("feeType")or"zero_fees");c=[]
 for m in v:
  F=str(m.get("groupItemTitle")or m.get("question")or"");B=parse_bucket_bounds(F)
  if not B:continue
  H,M,L=B;i=m.get("clobTokenIds")
  if Z0(i,str):
   try:i=json.loads(i)
   except Z5:i=[]
  if not i or len(i)<2:continue
  a=None
  if m.get("closed"):
   E=m.get("outcomePrices")
   if Z0(E,str):
    try:E=json.loads(E)
    except Z5:E=None
   if Z0(E,list)and len(E)>=2:
    try:
     if float(E[0])>=.99:a=1
     elif float(E[1])>=.99:a=0
    except Z5:pass
  g=m.get("feeSchedule")if Z0(m.get("feeSchedule"),dict)else{};l=bool(m.get("feesEnabled",False));p=float(g.get("rate")or.0);s=p if(l and p>.0)else.0;w=float(g.get("exponent")or 1.);C=m.get("negRisk")if m.get("negRisk")is not None else ev.get("negRisk");t=bool(C)if C is not None else None;k=str(m.get("questionID")or"").strip();j=None
  if k.startswith("0x")and len(k)==66:
   try:j=int(k[-2:],16)
   except Z6:j=None
  c.append(WeatherBucket(market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),label=F,question=str(m.get("question")or F),yes_token=str(i[0]),no_token=str(i[1]),unit=H,low_bound=M,high_bound=L,outcome_yes_resolved=a,fee_rate=s,fee_exponent=w,neg_risk=t,rewards_min_size=float(m.get("rewardsMinSize")or.0),rewards_max_spread=float(m.get("rewardsMaxSpread")or.0),question_index=j))
 if len(c)<4:return None
 c.sort(key=lambda b:(b.low_bound,b.high_bound))
 if any(b.fee_rate>.0 for b in c):n="fees_enabled"
 return WeatherEventSpec(event_id=str(ev.get("id")or""),slug=str(ev.get("slug")or""),series_slug=r,title=y,icao=f,city=G,lat=I,lon=J,tz_name=D,obs_date=o,metric=A,unit=c[0].unit,fee_type=n,end_date_iso=u,buckets=c)
def parse_hko_csv_observations(raw_1min_csv,raw_maxmin_csv,obs_date,tz_name="Asia/Hong_Kong"):
 m=ZoneInfo(tz_name);c=datetime(obs_date.year,obs_date.month,obs_date.day,0,0,tzinfo=m);h=None;a=None;d=None;f=None
 for l in(raw_1min_csv or"").splitlines():
  b=[p.strip()for p in l.split(",")]
  if len(b)>=3 and b[1]in("HK Observatory","Hong Kong Observatory")and len(b[0])>=12 and b[0][:12].isdigit():
   try:
    g=datetime.strptime(b[0][:12],"%Y%m%d%H%M").replace(tzinfo=m)
    if g.date()==obs_date:h=float(b[2]);a=g
   except Z6:pass
 for l in(raw_maxmin_csv or"").splitlines():
  b=[p.strip()for p in l.split(",")]
  if len(b)>=4 and b[1]in("HK Observatory","Hong Kong Observatory")and len(b[0])>=12 and b[0][:12].isdigit():
   try:
    g=datetime.strptime(b[0][:12],"%Y%m%d%H%M").replace(tzinfo=m)
    if g.date()==obs_date:
     if b[2]and b[2].upper()!="N/A":d=float(b[2])
     if b[3]and b[3].upper()!="N/A":f=float(b[3])
     if a is None:a=g
   except Z6:pass
 if a is None:return[]
 k=[]
 if f is not None:j=min(a,c+timedelta(minutes=1));k.append(MetarObservation("HKO",j.astimezone(timezone.utc),j,f,True,f"HKO_MIN {f:.1f}C"))
 if d is not None:i=min(a,c+timedelta(minutes=2));k.append(MetarObservation("HKO",i.astimezone(timezone.utc),i,d,True,f"HKO_MAX {d:.1f}C"))
 e=h if h is not None else(d if d is not None else f)
 if e is not None:k.append(MetarObservation("HKO",a.astimezone(timezone.utc),a,e,True,f"HKO_1M {e:.1f}C"))
 k.sort(key=lambda o:o.utc_dt);return k
def fetch_hko_observations_sync(obs_date,tz_name="Asia/Hong_Kong",timeout=7.):
 c="";d="";g={"User-Agent":"DominusWeatherEngine/1.0"}
 try:c=urllib.request.urlopen(urllib.request.Request(HKO_1MIN_CSV_URL,headers=g),timeout=timeout).read().decode("utf-8-sig",errors="ignore")
 except Z5:pass
 try:d=urllib.request.urlopen(urllib.request.Request(HKO_MAXMIN_CSV_URL,headers=g),timeout=timeout).read().decode("utf-8-sig",errors="ignore")
 except Z5:pass
 b=parse_hko_csv_observations(c,d,obs_date,tz_name)
 if b:return b
 try:
  i=json.loads(urllib.request.urlopen(urllib.request.Request(HKO_RHRREAD_URL,headers=g),timeout=timeout).read().decode("utf-8"));e=i.get("temperature")or{};a=str(e.get("recordTime")or"");f=datetime.fromisoformat(a).astimezone(ZoneInfo(tz_name))if a else datetime.now(ZoneInfo(tz_name))
  if f.date()==obs_date:
   for h in e.get("data")or[]:
    if"Observatory"in str(h.get("place")or""):v=float(h["value"]);return[MetarObservation("HKO",f.astimezone(timezone.utc),f,v,False,f"HKO_RHR {v:.1f}C")]
 except Z5:pass
 return[]
def fetch_metar_observations_sync(icao,obs_date,tz_name,timeout=8.):
 if icao.upper()=="HKO":return fetch_hko_observations_sync(obs_date,tz_name,timeout=timeout)
 x=ZoneInfo(tz_name);a=datetime(obs_date.year,obs_date.month,obs_date.day,0,0,tzinfo=x);g=a+timedelta(days=1);f=g.astimezone(timezone.utc)+timedelta(hours=3);i=datetime.now(timezone.utc);e=min(i,f);m=(i-a.astimezone(timezone.utc)).total_seconds()/86400.;b={}
 def d(parsed_obs):
  y=int(parsed_obs.utc_dt.timestamp());o=b.get(y)
  if(o is None or parsed_obs.is_corrected or(not o.is_corrected and(parsed_obs.has_t_remark or not o.has_t_remark))):b[y]=parsed_obs
 if m<=13.5:
  s=e.strftime("%Y-%m-%dT%H:%M:%SZ");w=f"{AWC_METAR_URL}?ids={icao.upper()}&format=raw&date={s}&hours=36"
  try:
   t=urllib.request.Request(w,headers={"User-Agent":"DominusWeatherEngine/1.0"});n=urllib.request.urlopen(t,timeout=timeout).read().decode("utf-8",errors="ignore")
   for u in reversed(n.splitlines()):
    c=parse_metar_line(u,icao,e,tz_name)
    if c and c.local_dt.date()==obs_date:d(c)
  except Z5:pass
 if not b:
  h=a.astimezone(timezone.utc)-timedelta(hours=2);k=g.astimezone(timezone.utc)+timedelta(hours=2);p=icao.upper()[1:]if(len(icao)==4 and icao.upper().startswith("K"))else icao.upper();r=urllib.parse.urlencode({"station":p,"data":"metar","year1":h.year,"month1":h.month,"day1":h.day,"year2":k.year,"month2":k.month,"day2":k.day,"tz":"Etc/UTC","format":"onlycomma","latlon":"no","elev":"no","missing":"M","trace":"T","direct":"no","report_type":["3","4"]},doseq=True)
  try:
   t=urllib.request.Request(f"{IEM_ASOS_URL}?{r}",headers={"User-Agent":"DominusWeatherEngine/1.0"});q=urllib.request.urlopen(t,timeout=timeout+4.).read().decode("utf-8",errors="ignore")
   for v in q.splitlines()[1:]:
    j=v.split(",",2)
    if len(j)<3:continue
    try:l=datetime.strptime(j[1].strip(),"%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except Z6:continue
    c=parse_metar_line(j[2],icao,l,tz_name,explicit_utc_dt=l)
    if c and c.local_dt.date()==obs_date:d(c)
  except Z5:pass
 return sorted(b.values(),key=lambda o:o.utc_dt)
def compute_weather_probabilities(spec,eval_utc,metars_so_far,ensemble_hourly_c,forecast_sigma_base_c=1.15,bias_decay_tau_hr=6.,taf_extreme_c=None):
 tz=ZoneInfo(spec.tz_name);c=eval_utc.astimezone(tz);K=datetime(spec.obs_date.year,spec.obs_date.month,spec.obs_date.day,0,0,tzinfo=tz);x=K+timedelta(days=1);g=[o for o in metars_so_far if o.utc_dt<=eval_utc and o.local_dt.date()==spec.obs_date];S=len(g)>0;m=g[-1]if S else None;G=any(bool(Z1(o,"is_corrected",False))for o in g);C=any(bool(Z1(o,"has_maintenance_indicator",False))for o in g);s=has_metar_oracle_contradiction(g)
 if S:
  if spec.metric=="HIGH":a=max(o.temp_c for o in g)
  else:a=min(o.temp_c for o in g)
  e=celsius_to_market_int(a,spec.unit)
 else:a=None;e=None
 V=.0;J=bias_decay_tau_hr;k=False;d=False
 if m is not None:
  N=[o for o in g if(eval_utc-o.utc_dt).total_seconds()<=12600.][-3:];k=any(o.has_convective_precip for o in g if(eval_utc-o.utc_dt).total_seconds()<=7200.);Y=c.hour+c.minute/60.;D=(spec.metric=="HIGH"and 9.<=Y<=16.25 and a is not None and(a-m.temp_c)>=1.2)
  if ensemble_hourly_c and N:
   n=[]
   for ah in N:
    ad=int(round(ah.utc_dt.timestamp()/3600.)*3600);L=ensemble_hourly_c.get(ad)
    if L:Z=sum(L)/len(L);n.append(ah.temp_c-Z)
   if n:
    n.sort()
    if len(n)==3:O=n[1]
    else:O=sum(n)/len(n)
    V=max(-1.5,min(1.5,O))
    if spec.metric=="HIGH"and O<-.35 and(k or D):d=True;V=max(-.45,O*.2);J=min(bias_decay_tau_hr,1.2)
  elif k or D:d=spec.metric=="HIGH"
 r=[];ab=max(K,c.replace(minute=0,second=0,microsecond=0)+timedelta(hours=1))
 while ab<x:r.append(int(ab.astimezone(timezone.utc).timestamp()));ab+=timedelta(hours=1)
 if c<x and not r:r.append(int(x.astimezone(timezone.utc).timestamp()))
 y=[len(ensemble_hourly_c[t])for t in r if t in ensemble_hourly_c and ensemble_hourly_c[t]]
 if not y and ensemble_hourly_c:y=[len(v)for v in ensemble_hourly_c.values()if v]
 W=min(y)if y else 0;aj=[-2.1,-1.5,-1.1,-.75,-.45,-.2,.0,.2,.45,.75,1.1,1.5,2.1];E=[.0 for _ in spec.buckets];B=.0;h=[];q=len(r)
 if c>=x and e is not None:
  for ak,b in enumerate(spec.buckets):E[ak]=1. if b.contains_rounded(e)else.0
  B=1.
 elif W>0 and q>0:
  R=forecast_sigma_base_c*min(1.,math.sqrt(max(1.,q)/10.))
  if W>=15:I=max(.45,.55*R)
  else:I=max(.75,R)
  if d:I*=1.45
  for ao in range(W):
   l=[]
   for al in r:
    ai=ensemble_hourly_c.get(al)
    if not ai:continue
    v=ai[min(ao,len(ai)-1)];an=max(.0,(al-eval_utc.timestamp())/3600.);X=V*math.exp(-an/max(.5,J));l.append(v+X)
   if not l:continue
   A=max(l)if spec.metric=="HIGH"else min(l)
   if taf_extreme_c is not None and math.isfinite(float(taf_extreme_c)):A=.85*A+.15*float(taf_extreme_c)
   h.append(A)
   for z in aj:
    w=math.exp(-.5*z*z);P=A+z*I
    if a is not None:ae=max(a,P)if spec.metric=="HIGH"else min(a,P)
    else:ae=P
    af=celsius_to_market_int(ae,spec.unit)
    for am,b in enumerate(spec.buckets):
     if b.contains_rounded(af):E[am]+=w;break
    B+=w
 U=.0
 if len(h)>=4:ac=sorted(h);ap=ac[int(.25*(len(ac)-1))];aq=ac[int(.75*(len(ac)-1))];U=max(.0,aq-ap)
 if B<=.0:T=[1./len(spec.buckets)for _ in spec.buckets]
 else:T=[max(.001,min(.998,w/B))for w in E];ar=sum(T);T=[p/ar for p in T]
 f=False;j=.0;H=None;i=.0
 if S and m is not None and a is not None and e is not None:
  F=c.hour+c.minute/60.
  for ak,b in enumerate(spec.buckets):
   if b.contains_rounded(e):H=ak;i=T[ak];break
  if spec.metric=="HIGH":
   j=a-m.temp_c;aa=17.5 if(k or d)else 15.75;ag=(c.date()>spec.obs_date)or(c.date()==spec.obs_date and F>=aa)
   if ag and(c.date()>spec.obs_date or j>=.8)and i>=.88:f=True
  else:
   u=m.temp_c-a;j=u;Q=(c.date()>spec.obs_date)or(c.date()==spec.obs_date and F>=22.5);M=(c.date()==spec.obs_date and 9.5<=F<22.5 and u>=2.5 and W>=15 and bool(h)and min(h)>=(a+2.)and i>=.93)
   if((Q and i>=.9 and(c.date()>spec.obs_date or u>=1.))or M):f=True
  if G or s or(C and q>0):f=False
 return{"probs":T,"has_obs":S,"obs_count":len(g),"has_corrected_obs":G,"has_maintenance_obs":C,"has_oracle_contradiction":s,"latest_temp_c":m.temp_c if m else None,"running_ext_c":a,"running_ext_int":e,"bias_c":round(V,3),"convective_cold_pool":d,"ensemble_member_count":W,"peak_iqr_c":round(U,3),"rem_hours_count":q,"is_solar_lock":f,"cooling_cushion_c":round(j,2),"locked_bucket_idx":H,"p_locked_bucket":round(i,4)}
def fetch_live_ensemble_hourly_sync(lat,lon,timeout=8.):
 a={};n=(f"{OPEN_METEO_ENSEMBLE_URL}?latitude={lat:.4f}&longitude={lon:.4f}&hourly=temperature_2m&models=icon_seamless,gfs_seamless&past_days=1&forecast_days=3&timeformat=unixtime")
 for l in range(2):
  try:
   t=urllib.request.Request(n,headers={"User-Agent":"DominusWeatherEngine/1.0"});u=json.loads(urllib.request.urlopen(t,timeout=timeout).read().decode("utf-8"));h=u.get("hourly")or{};d=h.get("time")or[];j=sorted(k for k in h.keys()if k.startswith("temperature_2m"));b=[]
   for k in j:
    w=h.get(k)or[]
    if len(w)<len(d):continue
    e=[];f=None;c=0
    for o in w[:len(d)]:
     if o is not None:f=float(o);e.append(f)
     elif f is not None:c+=1;e.append(f)
     else:c=len(d);break
    if len(e)==len(d)and c<=max(2,len(d)//10):b.append(e)
   for q,x in enumerate(d):
    s=[y[q]for y in b]
    if s:a[int(x)]=s
   if a:break
  except Z5:
   if l==0:time.sleep(.45)
   else:pass
 r=f"{OPEN_METEO_FORECAST_URL}?latitude={lat:.4f}&longitude={lon:.4f}&hourly=temperature_2m&models=ecmwf_ifs025&past_days=1&forecast_days=3&timeformat=unixtime"
 try:
  t=urllib.request.Request(r,headers={"User-Agent":"DominusWeatherEngine/1.0"});m=json.loads(urllib.request.urlopen(t,timeout=timeout).read().decode("utf-8"));p=m.get("hourly")or{};i=p.get("time")or[];g=p.get("temperature_2m")or p.get("temperature_2m_ecmwf_ifs025")or[]
  for q,x in enumerate(i):
   if q<len(g)and g[q]is not None:v=float(g[q]);a.setdefault(int(x),[]).extend([v]*8)
 except Z5:pass
 return a
def fetch_historical_nwp_hourly_sync(lat,lon,start_date,end_date,timeout=10.):
 j=(f"{OPEN_METEO_HIST_FORECAST_URL}?latitude={lat:.4f}&longitude={lon:.4f}&start_date={start_date.isoformat()}&end_date={end_date.isoformat()}&hourly=temperature_2m&models=ecmwf_ifs025,gfs_seamless,icon_seamless&timeformat=unixtime");i=urllib.request.Request(j,headers={"User-Agent":"DominusWeatherEngine/1.0"});g=json.loads(urllib.request.urlopen(i,timeout=timeout).read().decode("utf-8"));a=g.get("hourly")or{};d=a.get("time")or[];c=sorted(k for k in a.keys()if k.startswith("temperature_2m"));h={}
 for f,l in enumerate(d):
  b=[]
  for k in c:
   e=a[k]
   if f<len(e)and e[f]is not None:
    v=float(e[f])
    if"ecmwf"in k:b.extend([v,v])
    else:b.append(v)
  if b:h[int(l)]=b
 return h
_TAF_TEMP_RE=re.compile(r"\bT([XN])(M?\d{2})/(\d{2})(\d{2})Z\b");AWC_TAF_URL="https://aviationweather.gov/api/data/taf";STATION_ROUTINE_RELEASE_MIN={"KLGA":(51,),"KORD":(51,),"KATL":(52,),"KDAL":(53,),"KHOU":(53,),"KMIA":(53,),"KSEA":(53,),"KSFO":(56,),"KDEN":(53,),"KAUS":(53,),"KLAX":(53,),"CYYZ":(0,),"EGLC":(20,50),"LFPB":(0,30),"EDDM":(20,50),"LIMC":(20,50),"EFHK":(20,50),"RJTT":(0,30),"RKSI":(0,30),"RKPK":(0,),"ZSPD":(0,),"ZGSZ":(0,),"RPLL":(0,),"LTAC":(20,50),"SAEZ":(0,),"NZWN":(0,30),"MMMX":(45,),"FACT":(0,30),"EHAM":(25,55),"MPMG":(0,),"LTFM":(20,50),"SBGR":(0,),"OPKC":(0,30),"VILK":(0,30),"OEJN":(0,),"LLBG":(20,50)}
def compute_adaptive_metar_poll_ttl(icao,metars_so_far=None,now_utc=None):
 if icao.upper()=="HKO":return 45.
 f=now_utc or datetime.now(timezone.utc);c=f.minute+f.second/60.;a=list(STATION_ROUTINE_RELEASE_MIN.get(icao.upper(),()))
 if metars_so_far:
  b=sorted({o.utc_dt.minute for o in metars_so_far[-4:]})
  for g in b:
   if g not in a:a.append(g)
 if not a:a=[0,51,53]
 for e in a:
  d=(c-float(e)+30.)%60.-30.
  if-1.<=d<=4.5:return 10.
 return 3e2
def parse_taf_temperature_extremes(raw_taf,icao,ref_utc,tz_name):
 if not raw_taf or icao.upper()not in raw_taf.upper():return{}
 o=ZoneInfo(tz_name);n={}
 for m in _TAF_TEMP_RE.finditer(raw_taf.upper()):
  k="HIGH"if m.group(1)=="X"else"LOW";d=m.group(2);e=-float(int(d[1:]))if d.startswith("M")else float(int(d));i,j=int(m.group(3)),min(23,int(m.group(4)));b=[]
  for h in(-16,0,16):
   l=ref_utc+timedelta(days=h)
   try:b.append(datetime(l.year,l.month,i,j,0,tzinfo=timezone.utc))
   except Z6:continue
  if not b:continue
  a=min(b,key=lambda c:abs((c-ref_utc).total_seconds()));f=a.astimezone(o).date();g=n.setdefault(f,{})
  if k=="HIGH":g["HIGH"]=max(g.get("HIGH",-999.),e)
  else:g["LOW"]=min(g.get("LOW",999.),e)
 return n
def fetch_taf_extremes_sync(icao,obs_date,tz_name,timeout=5.):
 if icao.upper()=="HKO":return{}
 d=f"{AWC_TAF_URL}?ids={icao.upper()}&format=raw"
 try:c=urllib.request.Request(d,headers={"User-Agent":"DominusWeatherEngine/1.0"});b=urllib.request.urlopen(c,timeout=timeout).read().decode("utf-8",errors="ignore");a=parse_taf_temperature_extremes(b,icao,datetime.now(timezone.utc),tz_name);return dict(a.get(obs_date)or{})
 except Z5:return{}
def verify_weather_slate_partition(spec):
 if len(spec.buckets)<3:return False
 for k in range(-60,141):
  a=sum(1 for b in spec.buckets if b.contains_rounded(k))
  if a!=1:return False
 return True
def evaluate_weather_event_slate(spec,probs,bucket_books,target_budget_usd=10.,max_underround_sum=.985):
 g=verify_weather_slate_partition(spec);p=[];j=[]
 for J,b in enumerate(spec.buckets):
  L=bucket_books.get(b.market_id)or{};A=L.get("ask_yes");C=float(L.get("ask_yes_shares")or.0);z=L.get("ask_no");v=float(L.get("ask_no_shares")or.0);K=float(probs[J])if J<len(probs)else.0;y=max(.0,float(Z1(b,"fee_rate",.0)or.0));H=max(1.,float(Z1(b,"fee_exponent",1.)or 1.))
  if A is not None and.005<=float(A)<=.99 and C>=5.:s=float(A);F=y*((s*(1.-s))**H)if y>.0 else.0;D=s+F;p.append({"idx":J,"market_id":b.market_id,"label":b.label,"yes_token":b.yes_token,"ask_yes":s,"eff_ask_yes":round(D,6),"fee_per_share":round(F,6),"fee_rate":y,"fee_exponent":H,"ask_yes_shares":C,"prob":K,"edge":K-D})
  if z is not None and.005<=float(z)<=.995 and v>=5.:q=float(z);E=y*((q*(1.-q))**H)if y>.0 else.0;I=q+E;j.append({"idx":J,"market_id":b.market_id,"label":b.label,"yes_token":b.no_token,"no_token":b.no_token,"side":"NO","ask_yes":q,"eff_ask_yes":round(I,6),"fee_per_share":round(E,6),"fee_rate":y,"fee_exponent":H,"ask_yes_shares":v})
 f=None
 if g and len(p)==len(spec.buckets):
  d=sum(r["eff_ask_yes"]for r in p);u=sum(r["ask_yes"]for r in p);G=min(r["ask_yes_shares"]for r in p)
  if d<=max_underround_sum and G>=5.:
   k=max(5.,min(G,math.floor(float(target_budget_usd)/max(.1,d))))
   if k*d<=float(target_budget_usd)*1.25:f={"mode":"FULL_SLATE_DUTCH_ARB","side":"ALL_BUCKETS_YES","guaranteed_payout_per_set":1.,"sum_asks":round(d,5),"sum_raw_asks":round(u,5),"guaranteed_edge_per_set":round(1.-d,5),"equal_shares":float(k),"total_cost_usd":round(k*d,4),"guaranteed_profit_usd":round(k*(1.-d),4),"legs":p}
 if f is None and g and len(j)==len(spec.buckets)and len(spec.buckets)>=3:
  M=float(len(spec.buckets));l=M-1.;a=sum(r["eff_ask_yes"]for r in j);t=min(r["ask_yes_shares"]for r in j)
  if a<=l-(1.-max_underround_sum)and t>=5.:
   e=max(5.,min(t,math.floor(float(target_budget_usd)/max(.5,a))))
   if e*a<=float(target_budget_usd)*1.25:f={"mode":"FULL_SLATE_NO_COMPLEMENT_ARB","side":"ALL_BUCKETS_NO","guaranteed_payout_per_set":round(l,4),"sum_asks":round(a,5),"guaranteed_edge_per_set":round(l-a,5),"equal_shares":float(e),"total_cost_usd":round(e*a,4),"guaranteed_profit_usd":round(e*(l-a),4),"legs":j}
 w=sorted([r for r in p if r["edge"]>=.04],key=lambda x:x["edge"],reverse=True);n=None
 if len(w)>=2:
  i=w[:3];c=sum(r["eff_ask_yes"]for r in i);h=min(.999,sum(r["prob"]for r in i));o=min(r["ask_yes_shares"]for r in i);m=h-c
  if c<=.88 and h>=.72 and m>=.09 and o>=5.:B=max(5.,min(o,math.floor(float(target_budget_usd)/max(.1,c))));n={"mode":"CONSTRAINED_SUBSET_BASKET","sum_asks":round(c,5),"combined_prob":round(h,5),"expected_edge_per_set":round(m,5),"equal_shares":float(B),"total_cost_usd":round(B*c,4),"max_loss_usd":round(B*c,4),"legs":i}
 return{"partition_verified":g,"quoted_buckets":len(p),"total_buckets":len(spec.buckets),"full_slate_arb":f,"subset_basket":n}
NWS_API_LATEST_OBS_TMPL="https://api.weather.gov/stations/{icao}/observations/latest";NWS_API_CLI_LIST_TMPL="https://api.weather.gov/products/types/CLI/locations/{wfo}";NWS_API_USER_AGENT="DominusWeatherEngine/1.0 (contact@dominus-research.local)";WEATHER_NEIGHBOR_STATIONS={"KLGA":("KJFK","KEWR","KTEB"),"KJFK":("KLGA","KEWR"),"KORD":("KMDW","KPWK"),"KMDW":("KORD",),"KMIA":("KOPF","KFLL"),"KSEA":("KBFI","KPAE"),"KDFW":("KDAL","KAFW"),"KDAL":("KDFW",),"KLAX":("KSMO","KBUR"),"EGLC":("EGLL","EGKB"),"EGLL":("EGLC",)};_NWS_CLI_MAX_RE=re.compile(r"TEMPERATURE\s*\(F\).*?MAXIMUM\s+(-?\d+)\s+",re.IGNORECASE|re.DOTALL);_NWS_CLI_MIN_RE=re.compile(r"TEMPERATURE\s*\(F\).*?MINIMUM\s+(-?\d+)\s+",re.IGNORECASE|re.DOTALL);_NWS_DSM_MAX_RE=re.compile(r"\bMS\s+\d+\s+\d{4}/\d{2}/\d{2}\b.*?\b(-?\d{1,3})/(-?\d{1,3})\b")
def fetch_nws_latest_observation_sync(icao,tz_name="America/New_York",*,timeout=3.):
 k=str(icao or"").strip().upper()
 if len(k)!=4:return None
 m=NWS_API_LATEST_OBS_TMPL.format(icao=k)
 try:
  l=urllib.request.Request(m,headers={"User-Agent":NWS_API_USER_AGENT,"Accept":"application/geo+json"});d=json.loads(urllib.request.urlopen(l,timeout=timeout).read().decode("utf-8",errors="ignore"));c=d.get("properties")if Z0(d,dict)else None
  if not Z0(c,dict):return None
  a=str(c.get("rawMessage")or"").strip();f=str(c.get("timestamp")or"").strip();b=datetime.fromisoformat(f.replace("Z","+00:00"))if f else datetime.now(timezone.utc)
  if a:
   e=parse_metar_line(a,k,b,tz_name,explicit_utc_dt=b)
   if e is not None:return e
  if a.upper().startswith("SPECI ")or" SPECI "in a.upper()or"$"in a:return None
  h=c.get("temperature")if Z0(c.get("temperature"),dict)else{};i=h.get("value")
  if i is None:return None
  j=float(i);g=b.astimezone(ZoneInfo(tz_name));return MetarObservation(icao=k,utc_dt=b,local_dt=g,temp_c=j,has_t_remark=False,raw_line=a or f"NWS_JSON {k} {j:.1f}C",is_corrected=False,has_maintenance_indicator=False)
 except Z5:return None
def parse_nws_dsm_or_cli_text(text,*,product_type="CLI"):
 b=str(text or"")
 if not b.strip():return None
 e=str(product_type or"CLI").upper();c=_NWS_CLI_MAX_RE.search(b);d=_NWS_CLI_MIN_RE.search(b)
 if c:return{"product_type":e,"max_temp_f":float(c.group(1)),"min_temp_f":float(d.group(1))if d else None,"is_final_cli":e=="CLI"}
 a=_NWS_DSM_MAX_RE.search(b)
 if a:return{"product_type":"DSM","max_temp_f":float(a.group(1)),"min_temp_f":float(a.group(2)),"is_final_cli":False}
 return None
def check_neighbor_station_temp_anomaly(primary_obs,neighbor_observations,*,max_delta_c=6.):
 if primary_obs.has_maintenance_indicator:return True,"D006_ASOS_DOLLAR_MAINTENANCE_FLAG"
 b=[o for o in neighbor_observations if o.icao!=primary_obs.icao and not o.has_maintenance_indicator and abs((o.utc_dt-primary_obs.utc_dt).total_seconds())<=5400.]
 if len(b)<2:return False,"INSUFFICIENT_NEIGHBORS"
 a=[abs(float(primary_obs.temp_c)-float(p.temp_c))for p in b]
 if min(a)>float(max_delta_c):return True,f"SPATIAL_SENSOR_ANOMALY_DELTA_{min(a):.2f}C"
 return False,"OK"
# ======================================================================================
# [06/16] MODULE: src/polymarket_research/barrier_onetouch_svi_engine.py
# PURPOSE: Option #2: Reflection-Principle Jump-SVI First-Passage One-Touch Barrier Pricer (Finalized 1m Wick Rule)
# ======================================================================================

import json;import logging;import math;import re;import urllib.request;from dataclasses import dataclass;from datetime import datetime,timezone;from typing import Any,Dict,List,Optional,Tuple;_INV_SQRT2=.7071067811865475
def _fast_norm_cdf(x):return.5*(1.+math.erf(x*_INV_SQRT2))
try:from src.polymarket_research.deribit_svi_surface import(GLOBAL_SVI_ENGINE,SVIParams,scale_svi_sticky_delta)
except Exception:GLOBAL_SVI_ENGINE=None;SVIParams=Any;scale_svi_sticky_delta=None
logger=logging.getLogger("BarrierOneTouchEngine");GAMMA_API_URL="https://gamma-api.polymarket.com";BINANCE_API_URL="https://api.binance.com";BINANCE_FAPI_URL="https://fapi.binance.com";HIT_SERIES=[("BTC","DAILY","bitcoin-hit-price-daily"),("BTC","WEEKLY","bitcoin-hit-price-weekly"),("BTC","MONTHLY","bitcoin-hit-price-monthly"),("ETH","DAILY","ethereum-hit-price-daily"),("ETH","WEEKLY","ethereum-hit-price-weekly"),("ETH","MONTHLY","ethereum-hit-price-monthly"),("SOL","DAILY","solana-hit-price-daily"),("SOL","WEEKLY","solana-hit-price-weekly"),("SOL","MONTHLY","solana-hit-price-monthly"),("XRP","DAILY","xrp-hit-price-daily"),("XRP","WEEKLY","xrp-hit-price-weekly"),("XRP","MONTHLY","xrp-hit-price-monthly"),("BNB","MONTHLY","bnb-hit-price-monthly"),("DOGE","MONTHLY","dogecoin-hit-price-monthly"),("HYPE","MONTHLY","hyperliquid-hit-price-monthly"),("GOOGL","MONTHLY","googl-hit-price-monthly"),("GOOGL","WEEKLY","google-hit-price-weekly"),("PLTR","MONTHLY","pltr-hit-price-monthly"),("PLTR","WEEKLY","palantir-hit-price-weekly"),("NVDA","MONTHLY","nvidia-hit-price-monthly"),("NVDA","WEEKLY","nvidia-hit-price-weekly"),("WTI","MONTHLY","crude-oil-cl-hit"),("WTI","WEEKLY","wti-crude-oil-hit-price-weekly"),("XAU","WEEKLY","gold-hit-price-weekly"),("XAU","MONTHLY","xauusd-hit-month"),("XAG","WEEKLY","silver-hit-price-weekly"),("XAG","MONTHLY","xagusd-hit-month"),("SPX","MONTHLY","spx-hit-price-monthly"),("NG","WEEKLY","natural-gas-hit-price-weekly"),("GAS","MONTHLY","us-gas-price-hit-monthly")];ASSET_BINANCE_SYMBOL={"BTC":"BTCUSDT","ETH":"ETHUSDT","SOL":"SOLUSDT","XRP":"XRPUSDT","BNB":"BNBUSDT","DOGE":"DOGEUSDT","HYPE":"HYPEUSDT"};ASSET_BINANCE_FUTURES_ONLY=frozenset({"HYPE"});ASSET_VOL_MULT_VS_BTC={"BTC":1.,"ETH":1.28,"SOL":1.75,"XRP":1.85,"BNB":1.45,"DOGE":2.1,"HYPE":2.35}
@dataclass
class BarrierRungSpec:event_id:str;series_slug:str;horizon_group:str;asset:str;market_id:str;condition_id:str;question:str;group_label:str;strike:float;direction:str;start_ts:float;end_ts:float;yes_token:str;no_token:str;fee_rate:float=.07;resolved_yes:Optional[int]=None;fee_exponent:float=1.;neg_risk:bool=False;uma_resolution_status:str="";neg_risk_augmented:bool=False;is_other_outcome:bool=False;is_placeholder_outcome:bool=False;neg_risk_market_id:str="";cancel_rule_tag:str="";tz_tag:str="UNSPECIFIED";oracle_feed:str="";desc_rule_sig:str=""
_STRIKE_MULTS={"k":1e3,"m":1e6,"mn":1e6,"million":1e6,"b":1e9,"bn":1e9,"billion":1e9,"t":1e12,"tn":1e12,"trillion":1e12};_STRIKE_TAIL_RE=r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?(?!,\d|\.\d|\d|[a-zA-Z%])";_EXPLICIT_DOLLAR_STRIKE_RE=re.compile(rf"\$\s*{_STRIKE_TAIL_RE}",re.I);_ANCHORED_BARRIER_STRIKE_RE=re.compile(rf"(?:↑|↓|\b(?:reach|hit|touch|dip(?:\s+to)?|drop(?:\s+to)?|above|below|over|under)\b)\s*\$?\s*{_STRIKE_TAIL_RE}",re.I)
def parse_strike_from_text(question,group_label=""):
 for b in(_EXPLICIT_DOLLAR_STRIKE_RE,_ANCHORED_BARRIER_STRIKE_RE):
  for d in(question,group_label):
   m=b.search(d)
   if m:
    c=m.group(1).replace(",","")
    try:
     a=float(c)
     if m.group(2):a*=_STRIKE_MULTS[m.group(2).lower()]
     if a>0:return a
    except ValueError:continue
 return None
def parse_barrier_direction(question,group_label=""):
 try:from src.polymarket_research.r3_pure_r0_models import b3_parse_barrier_direction as a;return a(question,group_label)
 except ImportError:return None
def parse_hit_event(ev,asset,horizon_group,series_slug):
 try:from src.polymarket_research.r3_pure_r0_models import b3_parse_hit_event_impl as a;return a(ev,asset,horizon_group,series_slug,BarrierRungSpec)
 except ImportError:return[]
def first_passage_touch_prob(spot,strike,tte_seconds,iv_annual,direction,wick_vol_multiplier=1.12,jump_tail_blend=.08,forward_drift_annual=.0,realized_vol_ratio=1.):
 if spot<=.0 or strike<=.0:return.0
 if direction=="UP"and spot>=strike:return 1.
 if direction=="DOWN"and spot<=strike:return 1.
 if tte_seconds<=1.:return.0
 d=tte_seconds/(365.25*86400.);b=abs(math.log(strike/spot));f=max(-.3,min(.4,float(forward_drift_annual or.0)))
 def a(sig):
  k=max(.08,min(4.,sig));l=k*math.sqrt(d)
  if l<=1e-8:return.0
  n=(f-.5*(k**2))if direction=="UP"else(-f+.5*(k**2));o=(-b+n*d)/l;q=(-b-n*d)/l;m=max(-60.,min(60.,(2.*n*b)/(k**2)));p=_fast_norm_cdf(o)+math.exp(m)*_fast_norm_cdf(q);return max(1e-4,min(.9999,p))
 e=iv_annual*wick_vol_multiplier;g=a(e);j=a(e*1.65);i=max(.5,min(3.5,float(realized_vol_ratio or 1.)))**1.5;c=min(.35,max(.02,float(jump_tail_blend)*i))if abs(realized_vol_ratio-1.)>1e-6 else float(jump_tail_blend);h=(1.-c)*g+c*j;return max(1e-4,min(.9999,h))
def evaluate_barrier_no_net_ev(p_touch,ask_no,fee_rate=.07,min_net_ev_per_share=.035,max_loss_to_gain_ratio=9.):g=max(1e-4,min(.9999,1.-float(p_touch)));h=max(.01,min(.99,float(ask_no)));f=min(.5,max(.0,float(fee_rate)*(1.-h)))if float(fee_rate)>.0 else.0;b=h/(1.-f)if f>.0 else h;c=max(1e-6,1.-b);d=g-b;a=b/c;e=bool(d>=min_net_ev_per_share and a<=max_loss_to_gain_ratio);return{"eligible":e,"p_no":round(g,5),"eff_cost_no":round(b,5),"ev_net_per_share":round(d,5),"loss_to_gain_ratio":round(a,3)}
def get_wing_implied_vol(asset,spot,strike,tte_seconds,dvol_annual_override=None):
 b=asset.upper();a=max(1e-5,tte_seconds/(365.25*86400.));k=math.log(strike/spot)if(spot>0 and strike>0)else.0
 if dvol_annual_override is None and GLOBAL_SVI_ENGINE is not None:
  j=GLOBAL_SVI_ENGINE.get_svi_params(b,allow_sync_if_empty=True,target_tte_sec=tte_seconds)
  if j is not None:e=float(j.implied_vol(.0,t_override=a));f=float(j.implied_vol(k,t_override=a));return.5*(e+f),"DERIBIT_SVI_WING"
  if b in("SOL","XRP"):
   d=GLOBAL_SVI_ENGINE.get_svi_params("BTC",allow_sync_if_empty=True,target_tte_sec=tte_seconds)
   if d is not None:
    i=ASSET_VOL_MULT_VS_BTC.get(b,1.75)
    if scale_svi_sticky_delta is not None:g=scale_svi_sticky_delta(d,i,spot if spot>0 else 1e2);e=float(g.implied_vol(.0,t_override=a));f=float(g.implied_vol(k,t_override=a));return.5*(e+f),"BTC_SVI_STICKY_DELTA"
    return float(d.implied_vol(k/i,t_override=a)*i),"BTC_SVI_SCALED"
 h=dvol_annual_override if dvol_annual_override is not None else(.42*ASSET_VOL_MULT_VS_BTC.get(b,1.));c=1.+1.35*min(.25,abs(k))+(-.2*k if k<0 else.08*k);return max(.15,min(3.,h*c)),"DVOL_SMILE_PARAMETRIC"
def _is_barrier_row_blocked(q):return(str(q.get("market_id")or"").strip()in{"6707502","6707503"}or str(q.get("umaResolutionStatus")or q.get("uma_resolution_status")or"").strip().lower()=="disputed"or q.get("closed")is True or any(q.get(k)is False for k in("active","enableOrderBook","enable_order_book","acceptingOrders","accepting_orders"))or any(bool(q.get(k))for k in("neg_risk_augmented","is_other_outcome","is_placeholder_outcome")))
def _finite_pos_ts(val):
 if val in(None,""):return None
 try:f=float(val);return f if(math.isfinite(f)and f>.0)else None
 except(TypeError,ValueError):return None
_KNOWN_BARRIER_CANCEL_TAGS=frozenset({"50_50","NEGRISK_NO","NEGRISK_YES","CANCEL_RESOLVES_NO","CANCEL_RESOLVES_YES","CANCEL_RESOLVES_NEITHER","ATOMIC_COHORT"})
def _b3_row_tz_tag(q):
 c=str(q.get("tz_tag")or"").strip().upper()
 if c:return c
 b=[str(q.get(k)or"").strip()for k in("question","group_label","event_title","description")]
 if any(b):
  try:from src.polymarket_research.r3_pure_r0_models import b3_extract_tz_tag as a;return a(*b).upper()
  except ImportError:return"CONFLICTING_TZ_UNAVAILABLE"
 return""
def detect_barrier_monotonicity_boxes(quote_rows,fee_rate=.07,max_box_cost_net=.995,*,require_identity=False):
 C=[]
 for e in("UP","DOWN"):
  G=sorted([q for q in quote_rows if str(q.get("direction")or"").upper()==e and float(q.get("strike")or.0)>.0 and not _is_barrier_row_blocked(q)],key=lambda x:float(x["strike"]))
  for i in range(len(G)):
   for j in range(i+1,len(G)):
    E,D=G[i],G[j];v,u=float(E["strike"]),float(D["strike"])
    if u<=v*1.0005:continue
    if e=="UP":a,b=E,D;Q=f"YES(↑{v:g})+NO(↑{u:g})"
    else:a,b=D,E;Q=f"YES(↓{u:g})+NO(↓{v:g})"
    B=_finite_pos_ts(a.get("start_ts"));M=_finite_pos_ts(b.get("start_ts"))
    if B is None or M is None or B>M+1e-6:continue
    f=a.get("end_ts");m=b.get("end_ts")
    if(f is None)!=(m is None):continue
    if f is not None:
     z=_finite_pos_ts(f);H=_finite_pos_ts(m)
     if z is None or H is None or z<H-1e-6:continue
    h=bool(a.get("neg_risk",False));A=bool(b.get("neg_risk",False));c=str(a.get("cancel_rule_tag")or"").strip().upper();d=str(b.get("cancel_rule_tag")or"").strip().upper()
    if(c and c not in _KNOWN_BARRIER_CANCEL_TAGS)or(d and d not in _KNOWN_BARRIER_CANCEL_TAGS):continue
    o=c or("NEGRISK_NO"if h else"50_50");O=d or("NEGRISK_NO"if A else"50_50")
    if h!=A or o!=O or o in{"CANCEL_RESOLVES_NEITHER","VOID_REFUND","DIVERGENT"}or(not h and o not in{"50_50","ATOMIC_COHORT"}):continue
    r=lambda X,k:str(X.get(k)or"").strip();t,N=r(a,"event_id"),r(b,"event_id");l,w=r(a,"asset").upper(),r(b,"asset").upper()
    if t!=N or l!=w or r(a,"series_slug").lower()!=r(b,"series_slug").lower():continue
    p,F=r(a,"neg_risk_market_id"),r(b,"neg_risk_market_id")
    if p!=F or(h and not p and o!="ATOMIC_COHORT"):continue
    n,s=_b3_row_tz_tag(a),_b3_row_tz_tag(b)
    if n.startswith("CONFLICTING_TZ")or s.startswith("CONFLICTING_TZ")or((n or s)and n!=s):continue
    if require_identity and(not t or not l or not c or not d):continue
    try:
     from src.polymarket_research.r3_pure_r0_models import b3_rows_rule_compatible as y
     if not y(a,b,require_identity):continue
    except ImportError:continue
    U=a.get("ask_yes")if a.get("ask_yes")is not None else a.get("best_ask_yes");T=b.get("ask_no")if b.get("ask_no")is not None else b.get("best_ask_no")
    if U is None or T is None:continue
    S,R=float(U),float(T)
    if not(.01<=S<=.99 and.01<=R<=.99):continue
    L=float(a.get("fee_rate",fee_rate));K=float(b.get("fee_rate",fee_rate));J=float(a.get("fee_exponent",1.));I=float(b.get("fee_exponent",1.));P=lambda X,Y,Z:min(.5,(Y*((X*(1.-X))**Z))/X)if Y>.0 else.0;W,V=P(S,L,J),P(R,K,I);g=S/(1.-W)+R/(1.-V)
    if.9<=g<=max_box_cost_net:C.append({"direction":e,"label":Q,"low_strike":v,"high_strike":u,"leg_yes_market_id":str(a["market_id"]),"leg_yes_condition_id":str(a.get("condition_id")or""),"yes_token":str(a["yes_token"]),"yes_opp_token":str(a.get("no_token")or""),"leg_yes_fee_rate":L,"leg_yes_fee_exponent":J,"leg_no_market_id":str(b["market_id"]),"leg_no_condition_id":str(b.get("condition_id")or""),"no_token":str(b["no_token"]),"no_opp_token":str(b.get("yes_token")or""),"leg_no_fee_rate":K,"leg_no_fee_exponent":I,"box_cost_gross":round(S+R,5),"box_cost_net":round(g,5),"guaranteed_edge":round(1.-g,5)})
 C.sort(key=lambda x:x["box_cost_net"]);return C
def _fetch_finalized_klines(sym,st_ms,en_ms,interval,timeout):
 b=f"{BINANCE_FAPI_URL}/fapi/v1"if sym=="HYPEUSDT"else f"{BINANCE_API_URL}/api/v3";b+=f"/klines?symbol={sym}&interval={interval}&startTime={st_ms}&endTime={en_ms}&limit=1000";c=urllib.request.Request(b,headers={"User-Agent":"DominusBarrierEngine/1.0"});a=json.loads(urllib.request.urlopen(c,timeout=timeout).read().decode("utf-8"))
 if not isinstance(a,list):return[]
 return[r for r in a if len(r)>=7 and int(r[6])<=en_ms]
def fetch_binance_window_extremes_sync(asset,start_ts,end_ts,interval="1m",timeout=6.):
 h=ASSET_BINANCE_SYMBOL.get(asset.upper())
 if not h or end_ts<=start_ts:return None
 b=int(start_ts*1000);d=int(end_ts*1000);g=end_ts-start_ts
 try:
  a=[]
  if g>5.7e4 and interval in("1m","5m"):
   c=min(d,(b//3600000+1)*3600000+60000)
   if c>b:a.extend(_fetch_finalized_klines(h,b,c,"1m",timeout))
   a.extend(_fetch_finalized_klines(h,b,d,"1h",timeout));f=max(b,d-7200*1000);a.extend(_fetch_finalized_klines(h,f,d,"1m",timeout))
  else:a.extend(_fetch_finalized_klines(h,b,d,interval,timeout))
  if not a:return None
  j=max(float(r[2])for r in a);k=min(float(r[3])for r in a);e=max(a,key=lambda r:int(r[6]));i=float(e[4]);return j,k,i
 except Exception:return None
# ======================================================================================
# [07/16] MODULE: src/polymarket_research/multistrike_svi_scalper.py
# PURPOSE: Option #4: Deribit SVI Digital Pricer + Multi-Strike Ladder Monotonicity Box Scanner
# ======================================================================================

Z0=isinstance;Z5=Exception
import json;import logging;import math;import re;from dataclasses import dataclass;from datetime import datetime;from typing import Any,Dict,List,Optional,Tuple;_INV_SQRT2=.7071067811865475
def _fast_norm_cdf(x):return.5*(1.+math.erf(x*_INV_SQRT2))
def _fast_bs_call(F,K,T,sigma):
 if T<=.0 or sigma<=.0 or K<=.0 or F<=.0:return max(.0,F-K)
 a=sigma*math.sqrt(T);b=(math.log(F/K)+.5*(sigma**2)*T)/a;c=b-a;return F*_fast_norm_cdf(b)-K*_fast_norm_cdf(c)
def _fast_bl_digital(F,K,T_years,svi):a=max(1e-6,T_years);g=max(.01,K*.001);f=math.log((K+g)/F);e=math.log(max(1e-6,K-g)/F);d=_fast_bs_call(F,K+g,a,svi.implied_vol(f,t_override=a));c=_fast_bs_call(F,max(1e-6,K-g),a,svi.implied_vol(e,t_override=a));b=-(d-c)/(2.*g);return max(1e-4,min(.9999,b))
try:from src.polymarket_research.deribit_svi_surface import(GLOBAL_SVI_ENGINE,SVIParams,compute_breeden_litzenberger_digital,enforce_monotone_ladder_probabilities)
except Z5:GLOBAL_SVI_ENGINE=None;SVIParams=Any;compute_breeden_litzenberger_digital=None;enforce_monotone_ladder_probabilities=None
logger=logging.getLogger("MultiStrikeSVIScalper");STRIKE_SERIES=[("BTC","btc-multi-strikes-weekly"),("ETH","ethereum-multi-strikes-weekly"),("SOL","solana-multi-strikes-weekly"),("XRP","xrp-multi-strikes-weekly")];ASSET_VOL_MULT_VS_BTC={"BTC":1.,"ETH":1.28,"SOL":1.75,"XRP":1.85}
@dataclass
class StrikeRungSpec:event_id:str;series_slug:str;asset:str;title:str;market_id:str;condition_id:str;question:str;strike:float;is_downward:bool;end_ts:float;yes_token:str;no_token:str;fee_rate:float=.07;resolved_yes:Optional[int]=None
_EXPLICIT_DOLLAR_RE=re.compile(r"\$\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\b");_ANCHORED_STRIKE_RE=re.compile(r"\b(?:above|below|over|under|less than|greater than|higher than|lower than)\s+\$?\s*" r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\b",re.IGNORECASE);_CLEAN_LABEL_STRIKE_RE=re.compile(r"^\s*[↑↓><]?\s*\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\s*$")
def _extract_threshold_strike(q,gl):
 for c,d in((_EXPLICIT_DOLLAR_RE,q),(_EXPLICIT_DOLLAR_RE,gl),(_ANCHORED_STRIKE_RE,q),(_CLEAN_LABEL_STRIKE_RE,gl)):
  b=c.search(d)
  if b:
   try:
    a=float(b.group(1).replace(",",""))
    if b.group(2):a*=1e3
    if a>0:return a
   except ValueError:continue
 return None
def parse_multistrike_event(ev,asset,series_slug):
 d=str(ev.get("endDate")or"")
 if not d:return[]
 try:h=datetime.fromisoformat(d.replace("Z","+00:00")).timestamp()
 except Z5:return[]
 f=str(ev.get("title")or"");e=[]
 for m in ev.get("markets")or[]:
  q=str(m.get("question")or"");j=str(m.get("groupItemTitle")or"")
  if"between"in q.lower():continue
  c=_extract_threshold_strike(q,j)
  if c is None or c<=0:continue
  b=m.get("clobTokenIds")
  if Z0(b,str):
   try:b=json.loads(b)
   except Z5:b=[]
  if not b or len(b)<2:continue
  a=None
  if m.get("closed"):
   i=m.get("outcomePrices")
   if Z0(i,str):
    try:i=json.loads(i)
    except Z5:i=None
   if Z0(i,list)and len(i)>=2:
    try:
     if float(i[0])>=.99:a=1
     elif float(i[1])>=.99:a=0
    except Z5:pass
  g=any(w in q.lower()for w in("below","under","less than","lower than"));e.append(StrikeRungSpec(event_id=str(ev.get("id")or""),series_slug=series_slug,asset=asset.upper(),title=f,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),question=q,strike=c,is_downward=g,end_ts=h,yes_token=str(b[0]),no_token=str(b[1]),resolved_yes=a))
 e.sort(key=lambda r:r.strike);return e
def us_session_vol_multiplier(now_ts,end_ts):
 e=end_ts-now_ts
 if e<=0 or e>21600:return 1.
 a=int(now_ts//86400)*86400
 for c in(0,86400):
  b=a+c+12*3600+25*60;d=a+c+14*3600+30*60
  if max(now_ts,b)<min(end_ts,d):return 1.35
 return 1.
def evaluate_svi_digital_fair_value(asset,spot,strike,tte_seconds,is_downward=False,dvol_annual_override=None,now_ts=None):
 if spot<=0 or strike<=0 or tte_seconds<=0:return{"p_yes":.5,"p_no":.5,"iv_annual":.45,"z_sigma":.0,"source":"INVALID"}
 i=asset.upper();a=max(1e-6,tte_seconds/(365.25*86400.));c=us_session_vol_multiplier(now_ts,now_ts+tte_seconds)if now_ts is not None else 1.
 if dvol_annual_override is None and GLOBAL_SVI_ENGINE is not None:e=GLOBAL_SVI_ENGINE.evaluate_strike_probability(asset=i,spot=spot,strike=strike,tte_seconds=tte_seconds*(c**2),outcome="YES",is_downward_question=is_downward,allow_sync_fetch=True,target_tte_sec=tte_seconds);f=float(e["p_svi"]);b=float(e["svi_iv_annual"])*c;g=max(1e-6,b*math.sqrt(a));l=abs(math.log(spot/strike))/g;return{"p_yes":round(f,4),"p_no":round(1.-f,4),"iv_annual":round(b,4),"z_sigma":round(l,3),"source":e["source"]}
 j=(dvol_annual_override if dvol_annual_override is not None else(.42*ASSET_VOL_MULT_VS_BTC.get(i,1.)))*c;m=(j**2)*a
 if SVIParams is not Any:h=SVIParams(a=max(1e-8,m*.86),b=max(1e-7,m*.34),rho=-.12,m=.0,sigma=.05,t_years=a,forward_price=spot,calibrated_at=.0);k=math.log(strike/spot);b=h.implied_vol(k,t_override=a);d=_fast_bl_digital(spot,strike,a,h)
 else:b=j;g=max(1e-6,b*math.sqrt(a));n=(math.log(spot/strike)-.5*(b**2)*a)/g;d=_fast_norm_cdf(n)
 f=(1.-d)if is_downward else d;g=max(1e-6,b*math.sqrt(a));l=abs(math.log(spot/strike))/g;return{"p_yes":round(max(.001,min(.999,f)),4),"p_no":round(max(.001,min(.999,1.-f)),4),"iv_annual":round(b,4),"z_sigma":round(l,3),"source":"DVOL_SVI_BL"}
def detect_ladder_monotonicity_boxes(quote_rows,fee_rate=.07):
 g=[];d=sorted([r for r in quote_rows if not r.get("is_downward")],key=lambda x:x["strike"])
 for i in range(len(d)):
  for j in range(i+1,len(d)):
   k=d[i];h=d[j]
   if h["strike"]<=k["strike"]:continue
   c=float(k.get("ask_yes")or 1.);b=float(h.get("ask_no")or 1.)
   if not(.01<=c<=.98 and.01<=b<=.98):continue
   f=float(k.get("fee_rate",fee_rate)or.0);e=float(h.get("fee_rate",fee_rate)or.0);l=min(.5,max(.0,f*(1.-c)))if f>.0 else.0;m=min(.5,max(.0,e*(1.-b)))if e>.0 else.0;a=c/(1.-l)+b/(1.-m)
   if a<=.996:g.append({"low_strike":k["strike"],"high_strike":h["strike"],"low_market_id":k["market_id"],"high_market_id":h["market_id"],"yes_token_low":k["yes_token"],"no_token_high":h["no_token"],"ask_yes_low":c,"ask_no_high":b,"box_cost_net":round(a,5),"riskless_floor_edge":round(1.-a,5)})
 return g
def evaluate_coherent_strike_ladder(asset,spot,rungs,tte_seconds,now_ts=None):
 f=sorted([r for r in rungs if not r.is_downward],key=lambda x:x.strike);b=[];c={}
 for r in f:i=evaluate_svi_digital_fair_value(asset,spot,r.strike,tte_seconds,is_downward=False,now_ts=now_ts);b.append((r.strike,float(i["p_yes"])));c[r.strike]=i
 if enforce_monotone_ladder_probabilities is not None and b:e=enforce_monotone_ladder_probabilities(b)
 else:e={"strikes":[k for k,_ in b],"probs":[p for _,p in b],"interval_probs":[],"max_adjustment":.0}
 a={}
 for h,r in enumerate(f):g=float(e["probs"][h])if h<len(e["probs"])else float(c[r.strike]["p_yes"]);d=dict(c[r.strike]);d["p_yes_raw"]=d["p_yes"];d["p_yes"]=round(g,4);d["p_no"]=round(1.-g,4);a[r.market_id]=d
 return{"by_market_id":a,"strikes":e["strikes"],"probs":e["probs"],"interval_probs":e["interval_probs"],"max_adjustment":e["max_adjustment"]}
NEGRISK_SERIES=[("BTC","bitcoin-neg-risk-weekly"),("ETH","ethereum-neg-risk-weekly"),("SOL","solana-neg-risk-weekly"),("XRP","xrp-neg-risk-weekly")];DAILY_UPDOWN_SERIES=[("BTC","btc-up-or-down-daily"),("ETH","eth-up-or-down-daily"),("SOL","sol-up-or-down-daily"),("XRP","xrp-up-or-down-daily"),("BNB","bnb-up-or-down-daily"),("DOGE","dogecoin-up-or-down-daily")];ZERO_FEE_PYTH_DAILY_SERIES=[("EURUSD","eurusd-daily-up-or-down"),("GBPUSD","gbpusd-daily-up-or-down"),("USDJPY","usdjpy-daily-up-or-down"),("USDCHF","usdchf-daily-up-or-down"),("DXY","dxy-daily-up-or-down"),("GOLD","gold-daily-up-or-down"),("SILVER","silver-daily-up-or-down"),("OIL","oil-daily-up-or-down")]
@dataclass
class NegRiskBracketSpec:event_id:str;series_slug:str;asset:str;title:str;market_id:str;condition_id:str;question:str;bracket_kind:str;k_low:Optional[float];k_high:Optional[float];end_ts:float;yes_token:str;no_token:str;fee_rate:float=.07;resolution_source:str=""
@dataclass
class DailyUpDownSpec:event_id:str;series_slug:str;asset:str;title:str;market_id:str;condition_id:str;start_ts:float;end_ts:float;up_token:str;down_token:str;fee_rate:float=.07;resolution_source:str=""
_RANGE_LABEL_RE=re.compile(r"^\s*\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\s*[-–—]\s*" r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\s*$");_BETWEEN_Q_RE=re.compile(r"\bbetween\s+\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\s+and\s+" r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\b",re.IGNORECASE);_LOWER_TAIL_LABEL_RE=re.compile(r"^\s*<\s*\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\s*$");_UPPER_TAIL_LABEL_RE=re.compile(r"^\s*>\s*\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)\s*([kK])?\s*$")
def _num_with_k(num_s,k_s):
 a=float(num_s.replace(",",""))
 if k_s:a*=1e3
 return a
def parse_negrisk_bracket_event(ev,asset,series_slug):
 f=str(ev.get("endDate")or"")
 if not f:return[]
 try:r=datetime.fromisoformat(f.replace("Z","+00:00")).timestamp()
 except Z5:return[]
 l=str(ev.get("title")or"");s=str(ev.get("id")or"");e=[]
 for m in ev.get("markets")or[]:
  if m.get("closed")or m.get("acceptingOrders")is False:continue
  q=str(m.get("question")or"");v=str(m.get("groupItemTitle")or"");c=m.get("clobTokenIds")
  if Z0(c,str):
   try:c=json.loads(c)
   except Z5:c=[]
  if not Z0(c,list)or len(c)<2:continue
  a=None;p=None;o=None;d=_RANGE_LABEL_RE.match(v)or _BETWEEN_Q_RE.search(q)
  if d:
   t=_num_with_k(d.group(1),d.group(2));u=_num_with_k(d.group(3),d.group(4))
   if u>t>0:a="RANGE";p,o=t,u
  else:
   j=_LOWER_TAIL_LABEL_RE.match(v);i=_UPPER_TAIL_LABEL_RE.match(v);b=q.lower()
   if j or("less than"in b or"below"in b or"under"in b):
    h=_num_with_k(j.group(1),j.group(2))if j else _extract_threshold_strike(q,v)
    if h and h>0:a="LOWER_TAIL";o=h
   elif i or("greater than"in b or"above"in b or"over"in b):
    h=_num_with_k(i.group(1),i.group(2))if i else _extract_threshold_strike(q,v)
    if h and h>0:a="UPPER_TAIL";p=h
  if a is None:continue
  g=m.get("feeSchedule")or{};k=float(g.get("rate",.07)if m.get("feesEnabled",True)else.0);n=str(m.get("resolutionSource")or ev.get("resolutionSource")or"").strip().lower();e.append(NegRiskBracketSpec(event_id=s,series_slug=series_slug,asset=asset.upper(),title=l,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),question=q,bracket_kind=a,k_low=p,k_high=o,end_ts=r,yes_token=str(c[0]),no_token=str(c[1]),fee_rate=k,resolution_source=n))
 return e
def build_negrisk_cross_box_bundles(rungs,brackets,spot=.0,max_strike_dist_log=.14,tail_max_strike_dist_log=.24):
 if not rungs or not brackets:return[]
 if rungs[0].asset!=brackets[0].asset:return[]
 if abs(rungs[0].end_ts-brackets[0].end_ts)>2.:return[]
 k=sorted([r for r in rungs if not r.is_downward],key=lambda r:float(r.strike));l={round(float(r.strike),4):r for r in k};p={round(float(b.k_low),4):b for b in brackets if b.bracket_kind=="RANGE"and b.k_low is not None and b.k_high is not None};f=[]
 for c in brackets:
  if spot>.0:
   t=c.k_low if c.k_low is not None else(c.k_high or spot);q=tail_max_strike_dist_log if c.bracket_kind in("LOWER_TAIL","UPPER_TAIL")else max_strike_dist_log
   if t>0 and abs(math.log(t/spot))>q:continue
  if c.bracket_kind=="LOWER_TAIL"and c.k_high is not None:
   m=round(float(c.k_high),4);a=l.get(m);o=[r for r in k if float(r.strike)<float(c.k_high)-1e-6];e=p.get(m)
   if o:g=o[-1];f.append({"bundle_id":f"TAIL_LOW_OVERLAP_YES_{c.market_id}_{g.market_id}","label":f"NR_YES(<{c.k_high:g})+MS_YES(>{g.strike:g})","guaranteed_payout":1.,"pin_free_verified":True,"end_ts":c.end_ts,"legs":[{"token_id":c.yes_token,"opp_token_id":c.no_token,"condition_id":c.condition_id,"neg_risk":True,"strike":float(c.k_high),"side":"YES","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_YES<{c.k_high:g}"},{"token_id":g.yes_token,"opp_token_id":g.no_token,"condition_id":g.condition_id,"neg_risk":False,"strike":float(g.strike),"side":"YES","market_id":g.market_id,"fee_rate":g.fee_rate,"label":f"MS_YES>{g.strike:g}"}]})
   elif a is not None and e is not None:f.append({"bundle_id":f"TAIL_LOW_PIN_SAFE_BRIDGE_{c.market_id}_{e.market_id}_{a.market_id}","label":f"NR_YES(<{c.k_high:g})+NR_YES([{e.k_low:g},{e.k_high:g}])+MS_YES(>{a.strike:g})","guaranteed_payout":1.,"pin_free_verified":True,"end_ts":c.end_ts,"legs":[{"token_id":c.yes_token,"opp_token_id":c.no_token,"condition_id":c.condition_id,"neg_risk":True,"strike":float(c.k_high),"side":"YES","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_YES<{c.k_high:g}"},{"token_id":e.yes_token,"opp_token_id":e.no_token,"condition_id":e.condition_id,"neg_risk":True,"strike":float(e.k_high or c.k_high),"side":"YES","market_id":e.market_id,"fee_rate":e.fee_rate,"label":f"NR_YES[{e.k_low:g}-{e.k_high:g}]"},{"token_id":a.yes_token,"opp_token_id":a.no_token,"condition_id":a.condition_id,"neg_risk":False,"strike":float(a.strike),"side":"YES","market_id":a.market_id,"fee_rate":a.fee_rate,"label":f"MS_YES>{a.strike:g}"}]})
   if a is not None:f.append({"bundle_id":f"TAIL_LOW_NO_{c.market_id}_{a.market_id}","label":f"NR_NO(<{c.k_high:g})+MS_NO(>{a.strike:g})","guaranteed_payout":1.,"pin_free_verified":True,"end_ts":c.end_ts,"legs":[{"token_id":c.no_token,"opp_token_id":c.yes_token,"condition_id":c.condition_id,"neg_risk":True,"strike":float(c.k_high),"side":"NO","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_NO<{c.k_high:g}"},{"token_id":a.no_token,"opp_token_id":a.yes_token,"condition_id":a.condition_id,"neg_risk":False,"strike":float(a.strike),"side":"NO","market_id":a.market_id,"fee_rate":a.fee_rate,"label":f"MS_NO>{a.strike:g}"}]})
  elif c.bracket_kind=="UPPER_TAIL"and c.k_low is not None:
   a=l.get(round(float(c.k_low),4));s=(c.question or"").lower();j=any(u in s for u in("or above","or higher","at least",">="))
   if a is not None:
    f.append({"bundle_id":f"TAIL_HIGH_A_{c.market_id}_{a.market_id}","label":f"NR_YES(>{c.k_low:g})+MS_NO(>{a.strike:g})","guaranteed_payout":1.,"pin_free_verified":True,"end_ts":c.end_ts,"legs":[{"token_id":c.yes_token,"opp_token_id":c.no_token,"condition_id":c.condition_id,"neg_risk":True,"strike":float(c.k_low),"side":"YES","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_YES>{c.k_low:g}"},{"token_id":a.no_token,"opp_token_id":a.yes_token,"condition_id":a.condition_id,"neg_risk":False,"strike":float(a.strike),"side":"NO","market_id":a.market_id,"fee_rate":a.fee_rate,"label":f"MS_NO>{a.strike:g}"}]});n=[r for r in k if float(r.strike)<float(c.k_low)-1e-6]
    if not j:f.append({"bundle_id":f"TAIL_HIGH_B_{c.market_id}_{a.market_id}","label":f"NR_NO(>{c.k_low:g})+MS_YES(>{a.strike:g})","guaranteed_payout":1.,"pin_free_verified":True,"end_ts":c.end_ts,"legs":[{"token_id":c.no_token,"opp_token_id":c.yes_token,"condition_id":c.condition_id,"neg_risk":True,"strike":float(c.k_low),"side":"NO","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_NO>{c.k_low:g}"},{"token_id":a.yes_token,"opp_token_id":a.no_token,"condition_id":a.condition_id,"neg_risk":False,"strike":float(a.strike),"side":"YES","market_id":a.market_id,"fee_rate":a.fee_rate,"label":f"MS_YES>{a.strike:g}"}]})
    elif n:d=n[-1];f.append({"bundle_id":f"TAIL_HIGH_OVERLAP_B_{c.market_id}_{d.market_id}","label":f"NR_NO(>={c.k_low:g})+MS_YES(>{d.strike:g})","guaranteed_payout":1.,"pin_free_verified":True,"end_ts":c.end_ts,"legs":[{"token_id":c.no_token,"opp_token_id":c.yes_token,"condition_id":c.condition_id,"neg_risk":True,"strike":float(c.k_low),"side":"NO","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_NO>={c.k_low:g}"},{"token_id":d.yes_token,"opp_token_id":d.no_token,"condition_id":d.condition_id,"neg_risk":False,"strike":float(d.strike),"side":"YES","market_id":d.market_id,"fee_rate":d.fee_rate,"label":f"MS_YES>{d.strike:g}"}]})
  elif c.bracket_kind=="RANGE"and c.k_low is not None and c.k_high is not None:
   i=l.get(round(float(c.k_low),4));h=l.get(round(float(c.k_high),4))
   if i is not None and h is not None:f.append({"bundle_id":f"PART_1X_{c.market_id}_{i.market_id}_{h.market_id}","label":f"MS_NO(>{c.k_low:g})+NR_YES([{c.k_low:g},{c.k_high:g}])+MS_YES(>{c.k_high:g})","guaranteed_payout":1.,"end_ts":c.end_ts,"legs":[{"token_id":i.no_token,"side":"NO","market_id":i.market_id,"fee_rate":i.fee_rate,"label":f"MS_NO>{c.k_low:g}"},{"token_id":c.yes_token,"side":"YES","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_YES[{c.k_low:g}-{c.k_high:g}]"},{"token_id":h.yes_token,"side":"YES","market_id":h.market_id,"fee_rate":h.fee_rate,"label":f"MS_YES>{c.k_high:g}"}]});f.append({"bundle_id":f"COMP_2X_{c.market_id}_{i.market_id}_{h.market_id}","label":f"MS_YES(>{c.k_low:g})+NR_NO([{c.k_low:g},{c.k_high:g}])+MS_NO(>{c.k_high:g})","guaranteed_payout":2.,"end_ts":c.end_ts,"legs":[{"token_id":i.yes_token,"side":"YES","market_id":i.market_id,"fee_rate":i.fee_rate,"label":f"MS_YES>{c.k_low:g}"},{"token_id":c.no_token,"side":"NO","market_id":c.market_id,"fee_rate":c.fee_rate,"label":f"NR_NO[{c.k_low:g}-{c.k_high:g}]"},{"token_id":h.no_token,"side":"NO","market_id":h.market_id,"fee_rate":h.fee_rate,"label":f"MS_NO>{c.k_high:g}"}]})
 return f
def parse_daily_updown_event(ev,asset,series_slug):
 l=ev.get("markets")or[]
 if not l or not Z0(l[0],dict):return None
 m=l[0]
 if m.get("closed")or m.get("acceptingOrders")is False:return None
 d=str(m.get("eventStartTime")or"").strip();f=str(m.get("endDate")or ev.get("endDate")or"").strip()
 if not d or not f:return None
 try:e=datetime.fromisoformat(d.replace("Z","+00:00")).timestamp();i=datetime.fromisoformat(f.replace("Z","+00:00")).timestamp()
 except Z5:return None
 if abs((i-e)-86400.)>7200.:return None
 c=m.get("clobTokenIds")
 if Z0(c,str):
  try:c=json.loads(c)
  except Z5:c=[]
 a=m.get("outcomes")
 if Z0(a,str):
  try:a=json.loads(a)
  except Z5:a=[]
 if not Z0(c,list)or len(c)<2:return None
 j,h=0,1
 if Z0(a,list)and len(a)>=2:
  b=[str(o).strip().upper()for o in a]
  if"UP"in b and"DOWN"in b:j=b.index("UP");h=b.index("DOWN")
 g=m.get("feeSchedule")or{};k=float(g.get("rate",.07)if m.get("feesEnabled",True)else.0);return DailyUpDownSpec(event_id=str(ev.get("id")or""),series_slug=series_slug,asset=asset.upper(),title=str(m.get("question")or ev.get("title")or""),market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),start_ts=e,end_ts=i,up_token=str(c[j]),down_token=str(c[h]),fee_rate=k,resolution_source=str(m.get("resolutionSource")or"").strip().lower())
# ======================================================================================
# [08/16] MODULE: src/polymarket_research/same_oracle_dominance_box.py
# PURPOSE: Option #7 (D1): Same-Oracle 15m vs 5m Chainlink 60s-TWAP Structural Dominance Box Engine
# ======================================================================================

Z0=isinstance;Z5=Exception;Z6=ValueError
import json;import math;from dataclasses import dataclass;from datetime import datetime,timezone;CORE_LIVE_DOMINANCE_ASSETS=("BTC","ETH","SOL","XRP");EXPANSION_DOMINANCE_ASSETS=("BNB","DOGE","HYPE","ZEC");DOMINANCE_ASSETS=CORE_LIVE_DOMINANCE_ASSETS+EXPANSION_DOMINANCE_ASSETS;DOMINANCE_SERIES_SLUGS={"BTC":{"4h":"btc-up-or-down-4h","15m":"btc-up-or-down-15m","5m":"btc-up-or-down-5m"},"ETH":{"4h":"eth-up-or-down-4h","15m":"eth-up-or-down-15m","5m":"eth-up-or-down-5m"},"SOL":{"4h":"sol-up-or-down-4h","15m":"sol-up-or-down-15m","5m":"sol-up-or-down-5m"},"XRP":{"4h":"xrp-up-or-down-4h","15m":"xrp-up-or-down-15m","5m":"xrp-up-or-down-5m"},"BNB":{"4h":"bnb-up-or-down-4h","15m":"bnb-up-or-down-15m","5m":"bnb-up-or-down-5m"},"DOGE":{"4h":"doge-up-or-down-4h","15m":"doge-up-or-down-15m","5m":"doge-up-or-down-5m"},"HYPE":{"4h":"hype-up-or-down-4h","15m":"hype-up-or-down-15m","5m":"hype-up-or-down-5m"},"ZEC":{"4h":"zec-up-or-down-4h","15m":"zec-up-or-down-15m","5m":"zec-up-or-down-5m"}};METAL_DOMINANCE_ASSETS=("XAU","XAG");METAL_DOMINANCE_SERIES_SLUGS={"XAU":{"1h":"gold-up-or-down-1h","15m":"gold-up-or-down-15m"},"XAG":{"1h":"silver-up-or-down-1h","15m":"silver-up-or-down-15m"}};EMPIRICAL_BOX_ASSET_CAPS_USD={"BTC":150.,"ETH":75.,"SOL":22.,"XRP":22.,"BNB":22.,"HYPE":15.,"DOGE":15.,"ZEC":10.,"XAU":22.,"XAG":22.};MIN_CORRIDOR_BPS_BY_ASSET={"BTC":3.,"ETH":3.,"SOL":3.,"XRP":3.,"BNB":5.,"DOGE":5.,"HYPE":5.,"ZEC":6.,"XAU":4.,"XAG":4.}
def build_deterministic_updown_event_slug(asset,horizon,window_end_ts):
 c=HORIZON_TO_DURATION_SEC.get(str(horizon or"").strip().lower());e=str(asset or"").strip().upper();a={"BTC":"btc","ETH":"eth","SOL":"sol","XRP":"xrp","BNB":"bnb","DOGE":"doge","HYPE":"hype","ZEC":"zec"};d=a.get(e)
 if not c or not d or float(window_end_ts or.0)<=c:return None
 b=int(round(float(window_end_ts)-float(c)));return f"{d}-updown-{str(horizon).strip().lower()}-{b}"
POLYMARKET_CRYPTO_PRICE_URL="https://polymarket.com/api/crypto/crypto-price";GAMMA_EVENTS_URL="https://gamma-api.polymarket.com/events";HORIZON_TO_VARIANT={"4h":"fourhour","1h":"hourly","15m":"fifteen","5m":"fiveminute"};HORIZON_TO_DURATION_SEC={"4h":14400.,"1h":3600.,"15m":9e2,"5m":3e2}
@dataclass(frozen=True)
class TwapCandleMarketSpec:asset:str;horizon:str;market_id:str;condition_id:str;title:str;start_iso:str;end_iso:str;start_ts:float;end_ts:float;up_token:str;down_token:str;fee_rate:float;fee_exponent:float;neg_risk:bool;twap_lookback_sec:int;resolution_source:str
def _parse_iso_ts(iso_str):
 a=datetime.fromisoformat(str(iso_str).replace("Z","+00:00"))
 if a.tzinfo is None:a=a.replace(tzinfo=timezone.utc)
 return a.timestamp()
def parse_twap_candle_event(event,asset,horizon):
 if horizon not in HORIZON_TO_VARIANT:return None
 g=event.get("markets")or[]
 if not g or not Z0(g[0],dict):return None
 m=g[0]
 if m.get("closed")or m.get("acceptingOrders")is False:return None
 c=str(m.get("eventStartTime")or"").strip();f=str(m.get("endDate")or event.get("endDate")or"").strip()
 if not c or not f:return None
 try:l=_parse_iso_ts(c);p=_parse_iso_ts(f)
 except Z5:return None
 i=HORIZON_TO_DURATION_SEC[horizon]
 if abs((p-l)-i)>5.:return None
 u=m.get("cryptoMarketConfig")or{};h=str(m.get("resolutionSource")or"").strip().lower();t=str(m.get("description")or"").lower();j=bool(u.get("twapEnabled"))or("twap-60s-streams"in h)or("twap-60s-streams"in t);k=int(u.get("twapLookbackSeconds")or(60 if"twap-60s"in(h+t)else 0))
 if not j or k!=60:return None
 d=m.get("clobTokenIds")
 if Z0(d,str):
  try:d=json.loads(d)
  except Z5:d=[]
 a=m.get("outcomes")
 if Z0(a,str):
  try:a=json.loads(a)
  except Z5:a=[]
 if not Z0(d,list)or len(d)<2:return None
 q,n=0,1
 if Z0(a,list)and len(a)>=2:
  b=[str(o).strip().upper()for o in a]
  if"UP"in b and"DOWN"in b:q=b.index("UP");n=b.index("DOWN")
 e=m.get("feeSchedule")or{};r=float(e.get("rate",.07)if m.get("feesEnabled",True)else.0);s=float(e.get("exponent",1.));return TwapCandleMarketSpec(asset=asset.upper(),horizon=horizon,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),title=str(m.get("question")or event.get("title")or""),start_iso=c,end_iso=f,start_ts=l,end_ts=p,up_token=str(d[q]),down_token=str(d[n]),fee_rate=r,fee_exponent=s,neg_risk=bool(m.get("negRisk",False)),twap_lookback_sec=k,resolution_source=h)
def parse_metal_forex_candle_event(event,asset,horizon):
 r=str(asset or"").strip().upper()
 if r not in METAL_DOMINANCE_ASSETS or horizon not in("1h","15m"):return None
 h=event.get("markets")or[]
 if not h or not Z0(h[0],dict):return None
 m=h[0]
 if m.get("closed")or m.get("acceptingOrders")is False:return None
 d=str(m.get("eventStartTime")or"").strip();g=str(m.get("endDate")or event.get("endDate")or"").strip()
 if not d or not g:return None
 try:i=_parse_iso_ts(d);l=_parse_iso_ts(g)
 except Z5:return None
 if abs((l-i)-HORIZON_TO_DURATION_SEC[horizon])>5.:return None
 j=str(m.get("resolutionSource")or"").strip().lower();s=str(m.get("description")or"").lower();a=f"{r.lower()}-usd-forexprice-streams"
 if a not in j and a not in s:return None
 e=m.get("clobTokenIds")
 if Z0(e,str):
  try:e=json.loads(e)
  except Z5:e=[]
 b=m.get("outcomes")
 if Z0(b,str):
  try:b=json.loads(b)
  except Z5:b=[]
 if not Z0(e,list)or len(e)<2:return None
 n,k=0,1
 if Z0(b,list)and len(b)>=2:
  c=[str(o).strip().upper()for o in b]
  if"UP"in c and"DOWN"in c:n=c.index("UP");k=c.index("DOWN")
 f=m.get("feeSchedule")or{};p=float(f.get("rate",.07)if m.get("feesEnabled",True)else.0);q=float(f.get("exponent",1.));return TwapCandleMarketSpec(asset=r,horizon=horizon,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),title=str(m.get("question")or event.get("title")or""),start_iso=d,end_iso=g,start_ts=i,end_ts=l,up_token=str(e[n]),down_token=str(e[k]),fee_rate=p,fee_exponent=q,neg_risk=bool(m.get("negRisk",False)),twap_lookback_sec=0,resolution_source=j or f"https://data.chain.link/streams/{a}")
def verify_same_oracle_pair(m_long,m_short):
 if m_long.asset!=m_short.asset:return False
 if m_long.horizon not in HORIZON_TO_VARIANT or m_short.horizon not in HORIZON_TO_VARIANT:return False
 if m_long.horizon==m_short.horizon:return False
 if HORIZON_TO_DURATION_SEC[m_long.horizon]<=HORIZON_TO_DURATION_SEC[m_short.horizon]:return False
 if abs(m_long.end_ts-m_short.end_ts)>2.:return False
 a=str(m_long.resolution_source or"").strip().lower();b=str(m_short.resolution_source or"").strip().lower()
 if not a or not b or a!=b:return False
 if m_long.asset in METAL_DOMINANCE_ASSETS:return(m_long.twap_lookback_sec==0 and m_short.twap_lookback_sec==0 and f"{m_long.asset.lower()}-usd-forexprice-streams"in a)
 if m_long.twap_lookback_sec!=60 or m_short.twap_lookback_sec!=60:return False
 return True
def build_prev_15m_gamma_event_url(spec):a=int(round(spec.start_ts))-900;return f"{GAMMA_EVENTS_URL}?slug={spec.asset.lower()}-updown-15m-{a}"
def build_prev_5m_gamma_event_url(spec):a=int(round(spec.start_ts))-300;return f"{GAMMA_EVENTS_URL}?slug={spec.asset.lower()}-updown-5m-{a}"
def build_own_gamma_event_url(asset,horizon,start_ts_or_iso):a=_parse_iso_ts(start_ts_or_iso)if Z0(start_ts_or_iso,str)else float(start_ts_or_iso);return f"{GAMMA_EVENTS_URL}?slug={str(asset).lower()}-updown-{str(horizon).lower()}-{int(round(a))}"
def build_crypto_price_query_url(spec):
 if int(spec.twap_lookback_sec)!=60:raise Z6(f"60s Chainlink TWAP required, got twap_lookback_sec={spec.twap_lookback_sec}")
 a=HORIZON_TO_VARIANT[spec.horizon];return(f"{POLYMARKET_CRYPTO_PRICE_URL}?symbol={spec.asset}&eventStartTime={spec.start_iso}&variant={a}&endDate={spec.end_iso}&twapEnabled=true&twapLookbackSeconds=60")
def _is_verified_twap60_url(request_url):u=str(request_url or"");return("twapEnabled=true"in u)and("twapLookbackSeconds=60"in u)
def _extract_closed_gamma_meta_field(payload,field,request_url=None):
 e=payload[0]if Z0(payload,list)and payload else payload
 if not Z0(e,dict)or e.get("closed")is not True:return None
 if request_url and"slug="in str(request_url):
  a=str(request_url).split("slug=",1)[1].split("&",1)[0]
  if str(e.get("slug")or"")!=a:return None
 c=e.get("eventMetadata")
 if Z0(c,str):
  try:c=json.loads(c)
  except Z5:return None
 if not Z0(c,dict):return None
 b=c.get(field)
 if b is None:return None
 try:d=float(b)
 except(TypeError,Z6):return None
 return d if(math.isfinite(d)and d>.0)else None
def parse_authoritative_open_price(payload,*,request_url=None):
 b=_extract_closed_gamma_meta_field(payload,"finalPrice",request_url)
 if b is not None:return b
 if not Z0(payload,dict)or not _is_verified_twap60_url(request_url):return None
 if payload.get("cached")is not True and payload.get("completed")is not True:return None
 a=payload.get("openPrice")
 if a is None:return None
 try:c=float(a)
 except(TypeError,Z6):return None
 return c if(math.isfinite(c)and c>.0)else None
def parse_authoritative_close_price(payload,*,request_url=None):
 b=_extract_closed_gamma_meta_field(payload,"finalPrice",request_url)
 if b is not None:return b
 if not Z0(payload,dict)or payload.get("completed")is not True or not _is_verified_twap60_url(request_url):return None
 a=payload.get("closePrice")
 if a is None:return None
 try:c=float(a)
 except(TypeError,Z6):return None
 return c if(math.isfinite(c)and c>.0)else None
def parse_closed_gamma_event_settlement(payload,side,request_url=None):
 a=_extract_closed_gamma_meta_field(payload,"priceToBeat",request_url);c=_extract_closed_gamma_meta_field(payload,"finalPrice",request_url)
 if a is None or c is None:return None
 b=c>=a;d=b if str(side).strip().upper()=="UP"else(not b);return 1. if d else.0
def determine_dominance_legs(m15,k_15m,m5,k_5m,min_corridor_bps=2.5):
 if not verify_same_oracle_pair(m15,m5):return None
 if not(math.isfinite(k_15m)and k_15m>.0 and math.isfinite(k_5m)and k_5m>.0):return None
 d=min(k_15m,k_5m);e=max(k_15m,k_5m);a=((e-d)/d)*1e4
 if a<min_corridor_bps:return None
 c=m15.horizon.upper();b=m5.horizon.upper()
 if k_15m<k_5m:return{"regime":f"{c}_UP_PLUS_{b}_DOWN","k_low":k_15m,"k_high":k_5m,"corridor_bps":round(a,3),"leg_a":{"horizon":m15.horizon,"side":"UP","label":f"{c}_UP","market_id":m15.market_id,"condition_id":m15.condition_id,"token_id":m15.up_token,"opp_token_id":m15.down_token,"strike":k_15m,"fee_rate":m15.fee_rate,"fee_exponent":m15.fee_exponent,"neg_risk":m15.neg_risk},"leg_b":{"horizon":m5.horizon,"side":"DOWN","label":f"{b}_DOWN","market_id":m5.market_id,"condition_id":m5.condition_id,"token_id":m5.down_token,"opp_token_id":m5.up_token,"strike":k_5m,"fee_rate":m5.fee_rate,"fee_exponent":m5.fee_exponent,"neg_risk":m5.neg_risk}}
 else:return{"regime":f"{b}_UP_PLUS_{c}_DOWN","k_low":k_5m,"k_high":k_15m,"corridor_bps":round(a,3),"leg_a":{"horizon":m5.horizon,"side":"UP","label":f"{b}_UP","market_id":m5.market_id,"condition_id":m5.condition_id,"token_id":m5.up_token,"opp_token_id":m5.down_token,"strike":k_5m,"fee_rate":m5.fee_rate,"fee_exponent":m5.fee_exponent,"neg_risk":m5.neg_risk},"leg_b":{"horizon":m15.horizon,"side":"DOWN","label":f"{c}_DOWN","market_id":m15.market_id,"condition_id":m15.condition_id,"token_id":m15.down_token,"opp_token_id":m15.up_token,"strike":k_15m,"fee_rate":m15.fee_rate,"fee_exponent":m15.fee_exponent,"neg_risk":m15.neg_risk}}
def _sorted_asks(asks_raw,max_slip_cents):
 e=sorted([(float(a["price"]),float(a["size"]))for a in(asks_raw or[])if float(a.get("price",0))>.0 and float(a.get("size",0))>.0],key=lambda x:x[0])
 if not e:return[],1.,.0
 c=e[0][0];d=[(f,sz)for f,sz in e if f<=c+max_slip_cents+1e-9 and f<.99];b=sum(sz for _,sz in d);return d,c,b
def _buy_share_haircut(px,fee_rate,fee_exponent=1.):
 p=float(px);r=float(fee_rate or.0)
 if r<=.0 or p<=.0 or p>=1.:return.0
 a=r*((p*(1.-p))**float(fee_exponent or 1.));return min(.5,max(.0,a/p))
def _net_unit_cost_buy(px,fee_rate,fee_exponent=1.):p=float(px);h=_buy_share_haircut(p,fee_rate,fee_exponent);return p/(1.-h)if h>.0 else p
def _walk_exact_shares(asks_capped,shares_qty,fee_rate,fee_exponent=1.):
 if shares_qty<=0 or not asks_capped:return None
 k=float(shares_qty);f=.0;d=asks_capped[0][0];h=0
 for l,m in asks_capped:
  c=min(k,m)
  if c<=0:continue
  f+=c*l;d=l;h+=1;k-=c
  if k<=1e-8:break
 if k>1e-5:return None
 e=f/float(shares_qty);b=_buy_share_haircut(e,fee_rate,fee_exponent);g=e/(1.-b)if b>.0 else e;j=g-e;i=float(shares_qty)*j;a=float(shares_qty)*(1.-b);return{"shares":int(shares_qty),"net_shares":round(a,4),"share_haircut":round(b,6),"best_ask":round(asks_capped[0][0],4),"vwap":round(e,5),"worst_px":round(d,4),"spent_usd":round(f,4),"fee_usd":round(i,4),"eff_px":round(g,5),"levels":h}
def walk_equal_shares_dominance_box(asks_a_raw,asks_b_raw,target_budget_usd,fee_rate_a=.07,fee_rate_b=.07,fee_exponent_a=1.,fee_exponent_b=1.,max_box_cost_net=.995,max_slip_cents=.025,min_shares=5,min_box_notional_usd=4.85,min_box_cost_net=.9):
 n,i,y=_sorted_asks(asks_a_raw,max_slip_cents);o,j,z=_sorted_asks(asks_b_raw,max_slip_cents)
 if not n or not o:return{"filled":False,"reason":"EMPTY_BOOK","best_sum":round(i+j,4)}
 a=_net_unit_cost_buy(i,fee_rate_a,fee_exponent_a)+_net_unit_cost_buy(j,fee_rate_b,fee_exponent_b)
 if a<min_box_cost_net-.025 or(i+j)<.855:return{"filled":False,"reason":"SUSPECT_INVERTED_ANTI_BOX","best_a":round(i,4),"best_b":round(j,4),"l1_box_cost_net":round(a,5)}
 if a>max_box_cost_net+.015:return{"filled":False,"reason":"BOX_TOO_EXPENSIVE_L1","best_a":round(i,4),"best_b":round(j,4),"l1_box_cost_net":round(a,5),"avail_pair_shares":int(math.floor(min(y,z)))}
 c=int(math.floor(min(y,z)))
 if c<max(5,min_shares):return{"filled":False,"reason":"INSUFFICIENT_PAIR_SHARES","best_a":round(i,4),"best_b":round(j,4),"l1_box_cost_net":round(a,5),"avail_pair_shares":c}
 B=int(math.floor(float(target_budget_usd)/max(.1,a)));d=min(B,c)
 if d<max(5,min_shares):return{"filled":False,"reason":"BUDGET_BELOW_MIN_SHARES","l1_box_cost_net":round(a,5),"avail_pair_shares":c}
 u=_walk_exact_shares(n,d,fee_rate_a,fee_exponent_a);v=_walk_exact_shares(o,d,fee_rate_b,fee_exponent_b)
 if u is None or v is None:return{"filled":False,"reason":"WALK_FAILED","avail_pair_shares":c}
 f=u["spent_usd"]+v["spent_usd"];l=u["fee_usd"]+v["fee_usd"];h=f+l;b=h/float(d)
 if h>target_budget_usd*1.02:
  J=int(math.floor(float(target_budget_usd)/b))
  if J<max(5,min_shares):return{"filled":False,"reason":"TRIMMED_BELOW_MIN_SHARES","box_cost_net":round(b,5)}
  d=J;u=_walk_exact_shares(n,d,fee_rate_a,fee_exponent_a);v=_walk_exact_shares(o,d,fee_rate_b,fee_exponent_b)
  if u is None or v is None:return{"filled":False,"reason":"WALK_TRIM_FAILED"}
  f=u["spent_usd"]+v["spent_usd"];l=u["fee_usd"]+v["fee_usd"];h=f+l;b=h/float(d)
 def m(wa_d,wb_d):pa,pb=float(wa_d["worst_px"]),float(wb_d["worst_px"]);return round(_net_unit_cost_buy(pa,fee_rate_a,fee_exponent_a)+_net_unit_cost_buy(pb,fee_rate_b,fee_exponent_b),6)
 if m(u,v)>max_box_cost_net+1e-6:
  U=max(5,int(min_shares));H=set()
  for M in(n,o):
   I=.0
   for _,R in M:
    I+=R;S=int(math.floor(I+1e-9))
    if U<=S<d:H.add(S)
  A=False
  for D in sorted(H,reverse=True):
   K=_walk_exact_shares(n,D,fee_rate_a,fee_exponent_a);L=_walk_exact_shares(o,D,fee_rate_b,fee_exponent_b)
   if K is None or L is None:continue
   T=K["spent_usd"]+L["spent_usd"]
   if T<min_box_notional_usd:continue
   if m(K,L)<=max_box_cost_net+1e-6:d=D;u,v=K,L;f=T;l=u["fee_usd"]+v["fee_usd"];h=f+l;b=h/float(d);A=True;break
  if not A:return{"filled":False,"reason":"WORST_LIMIT_COST_ABOVE_CAP","best_a":round(i,4),"best_b":round(j,4),"box_cost_net":round(b,5),"worst_limit_cost_net":m(u,v),"l1_box_cost_net":round(a,5),"avail_pair_shares":c}
 E=float(u.get("share_haircut")or.0);F=float(v.get("share_haircut")or.0);N=max(E,F);w=math.ceil((float(d)/max(1e-6,1.-E))*1e2-1e-9)/1e2;x=math.ceil((float(d)/max(1e-6,1.-F))*1e2-1e-9)/1e2
 def k(asks_cap,req_sh,lim_px):
  ab=req_sh;ac=.0
  for ae,af in asks_cap:
   if ae>lim_px+1e-9:break
   ad=min(ab,af)
   if ad>.0:
    ac+=ad*ae;ab-=ad
    if ab<=1e-8:return True,ac
  return False,ac
 X,P=k(n,w,float(u["worst_px"]));Y,Q=k(o,x,float(v["worst_px"]))
 if X and Y and(P+Q)<=float(target_budget_usd)*1.02+1e-6:e=float(d);p=w;q=x;g=P+Q
 else:
  e=math.floor(float(d)*(1.-N)*1e2+1e-9)/1e2
  if e<5.-1e-9:return{"filled":False,"reason":"NET_PAIRED_SHARES_BELOW_5SH_MIN","best_a":round(i,4),"best_b":round(j,4),"net_paired_shares":round(e,4),"avail_pair_shares":c}
  p=min(float(d),math.ceil((e/max(1e-6,1.-E))*1e2-1e-9)/1e2);q=min(float(d),math.ceil((e/max(1e-6,1.-F))*1e2-1e-9)/1e2);V,Z=k(n,p,float(u["worst_px"]));W,aa=k(o,q,float(v["worst_px"]))
  if not(V and W):return{"filled":False,"reason":"DEPTH_CAP_GROSS_WALK_FAILED","best_a":round(i,4),"best_b":round(j,4),"avail_pair_shares":c}
  g=Z+aa
 s=min(p*max(1e-6,1.-E),q*max(1e-6,1.-F));t=g/max(1e-6,s);b=max(b,t);f=g;l=max(.0,g-e*(u["vwap"]+v["vwap"]));h=g;G=min(i,j);O=int(math.ceil(1./max(G,.01)-1e-9))
 if d<O or(p*i)<1.-1e-6 or(q*j)<1.-1e-6:return{"filled":False,"reason":"LEG_BELOW_1USD_MIN","best_a":round(i,4),"best_b":round(j,4),"l1_box_cost_net":round(a,5),"avail_pair_shares":c}
 if f<min_box_notional_usd:return{"filled":False,"reason":"BELOW_MIN_BOX_NOTIONAL","box_cost_net":round(b,5),"spent_usd":round(f,2)}
 if b<min_box_cost_net:return{"filled":False,"reason":"SUSPECT_INVERTED_ANTI_BOX","best_a":round(i,4),"best_b":round(j,4),"box_cost_net":round(b,5)}
 if b>max_box_cost_net:return{"filled":False,"reason":"BOX_COST_ABOVE_CAP","best_a":round(i,4),"best_b":round(j,4),"box_cost_net":round(b,5),"l1_box_cost_net":round(a,5),"avail_pair_shares":c}
 r=1.-b;C=round(min(y,z)*(i+j),2);return{"filled":True,"shares":int(d),"net_paired_shares":round(e,4),"leg_a_gross_shares":round(p,2),"leg_b_gross_shares":round(q,2),"best_ask":round(i+j,4),"vwap":round(f/float(d),5),"eff_px":round(b,5),"box_cost_net":round(b,5),"riskless_floor_per_pair":round(r,5),"guaranteed_min_profit_usd":round(e*r,4),"corridor_bonus_profit_usd":round(e*(2.-b),4),"slip_cents":round((f/float(d)-(i+j))*1e2,2),"spent_usd":round(f,4),"fee_usd":round(l,4),"fill_ratio":round(min(1.,h/max(1e-6,float(target_budget_usd))),4),"l1_usd":C,"avail_pair_shares":c,"avail_a_shares":round(y,2),"avail_b_shares":round(z,2),"leg_a_walk":u,"leg_b_walk":v,"levels":max(u["levels"],v["levels"])}
def compute_dominance_box_payout_from_close(close_px,k_low,k_high):a=1. if close_px>=k_low else.0;b=1. if close_px<k_high else.0;return a+b
def walk_equal_shares_multi_leg_box(legs_spec,target_budget_usd,guaranteed_payout_per_bundle=1.,max_bundle_cost_net=.992,max_slip_cents=.025,min_shares=5,min_box_notional_usd=4.85):
 if len(legs_spec)<2 or guaranteed_payout_per_bundle<=.0:return{"filled":False,"reason":"INVALID_BUNDLE_SPEC"}
 h=[];l=[];v=[];g=.0
 for E in legs_spec:
  capped,z,B=_sorted_asks(E.get("asks")or[],max_slip_cents)
  if not capped:return{"filled":False,"reason":"EMPTY_LEG_BOOK"}
  G=float(E.get("fee_rate",.07));F=float(E.get("fee_exponent",1.));h.append(capped);l.append(z);v.append(B);g+=_net_unit_cost_buy(z,G,F)
 if g>max_bundle_cost_net+.015:return{"filled":False,"reason":"BUNDLE_TOO_EXPENSIVE_L1","l1_bundle_cost_net":round(g,5)}
 e=int(math.floor(min(v)))
 if e<max(5,min_shares):return{"filled":False,"reason":"INSUFFICIENT_BUNDLE_SHARES","avail_bundle_shares":e}
 x=int(math.floor(float(target_budget_usd)/max(.1,g)));q=min(x,e)
 if q<max(5,min_shares):return{"filled":False,"reason":"BUDGET_BELOW_MIN_SHARES"}
 k=[]
 for E,capped in zip(legs_spec,h):
  w_i=_walk_exact_shares(capped,q,float(E.get("fee_rate",.07)),float(E.get("fee_exponent",1.)))
  if w_i is None:return{"filled":False,"reason":"LEG_WALK_FAILED"}
  k.append(w_i)
 d=sum(w["spent_usd"]for w in k);m=sum(w["fee_usd"]for w in k);j=d+m;a=j/float(q)
 if j>target_budget_usd*1.02:
  A=int(math.floor(float(target_budget_usd)/a))
  if A<max(5,min_shares):return{"filled":False,"reason":"TRIMMED_BELOW_MIN_SHARES"}
  q=A;k=[]
  for E,capped in zip(legs_spec,h):
   w_i=_walk_exact_shares(capped,q,float(E.get("fee_rate",.07)),float(E.get("fee_exponent",1.)))
   if w_i is None:return{"filled":False,"reason":"LEG_TRIM_WALK_FAILED"}
   k.append(w_i)
  d=sum(w["spent_usd"]for w in k);m=sum(w["fee_usd"]for w in k);j=d+m;a=j/float(q)
 def i(asks_cap,req_sh,lim_px):
  w=req_sh;H=.0
  for J,K in asks_cap:
   if J>lim_px+1e-9:break
   I=min(w,K)
   if I>.0:
    H+=I*J;w-=I
    if w<=1e-8:return True,H
  return False,H
 r=[float(w.get("share_haircut")or.0)for w in k];C=max(r)if r else.0;o=[math.ceil((float(q)/max(1e-6,1.-h_i))*1e2-1e-9)/1e2 for h_i in r];s=[i(capped,g_i,float(w_i["worst_px"]))for capped,g_i,w_i in zip(h,o,k)]
 if all(ok_i for ok_i,_ in s)and sum(sp_i for _,sp_i in s)<=float(target_budget_usd)*1.02+1e-6:b=float(q);f=o;c=sum(sp_i for _,sp_i in s)
 else:
  b=math.floor(float(q)*(1.-C)*1e2+1e-9)/1e2
  if b<5.-1e-9:return{"filled":False,"reason":"NET_BUNDLE_SHARES_BELOW_5SH_MIN","avail_bundle_shares":e}
  f=[min(float(q),math.ceil((b/max(1e-6,1.-h_i))*1e2-1e-9)/1e2)for h_i in r];u=[i(capped,g_i,float(w_i["worst_px"]))for capped,g_i,w_i in zip(h,f,k)]
  if not all(ok_i for ok_i,_ in u):return{"filled":False,"reason":"DEPTH_CAP_MULTI_LEG_WALK_FAILED","avail_bundle_shares":e}
  c=sum(sp_i for _,sp_i in u)
 p=c/max(1e-6,b);a=max(a,p);d=c;m=max(.0,c-b*sum(float(w["vwap"])for w in k));y=min(l);D=int(math.ceil(1./max(y,.01)-1e-9))
 if q<D or any((g_i*H)<1.-1e-6 for g_i,H in zip(f,l)):return{"filled":False,"reason":"LEG_BELOW_1USD_MIN","avail_bundle_shares":e}
 if d<min_box_notional_usd:return{"filled":False,"reason":"BELOW_MIN_BOX_NOTIONAL","spent_usd":round(d,2)}
 if a>max_bundle_cost_net:return{"filled":False,"reason":"BUNDLE_COST_ABOVE_CAP","bundle_cost_net":round(a,5),"l1_bundle_cost_net":round(g,5)}
 n=guaranteed_payout_per_bundle-a;t=round(min(v)*sum(l),2);return{"filled":True,"shares":int(q),"net_paired_shares":round(b,4),"leg_gross_shares":[round(g_i,2)for g_i in f],"best_ask":round(sum(l),4),"vwap":round(d/max(1e-6,b),5),"eff_px":round(a,5),"box_cost_net":round(a,5),"guaranteed_payout_per_bundle":round(guaranteed_payout_per_bundle,4),"riskless_floor_per_pair":round(n,5),"guaranteed_min_profit_usd":round(b*n,4),"spent_usd":round(d,4),"fee_usd":round(m,4),"l1_usd":t,"avail_bundle_shares":e,"leg_walks":k}
# ======================================================================================
# [09/16] MODULE: src/polymarket_research/exact_twap_lock_engine.py
# PURPOSE: Option #8 (S2): Final-45s 5m/15m Chainlink 60s-TWAP Kemna-Vorst Asian Variance + Student-t(df=5) Integral Lock
# ======================================================================================

import json;import math;import os;from pathlib import Path;DEFAULT_ANNUAL_IV_FLOORS={"BTC":.55,"ETH":.7,"SOL":.9,"XRP":.95,"BNB":.85,"DOGE":1.15,"ZEC":1.25,"HYPE":1.35};SECONDS_PER_YEAR=365.25*86400.;SHM_DIR=Path(os.getenv("PM_FAST_TICK_DIR","/dev/shm"))
def student_t_df4_cdf(z):
 if not math.isfinite(z):return.5
 b=z*z;s=math.sqrt(4.+b);a=.5+(z/(2.*s))*(1.+2./(4.+b));return max(.0,min(1.,a))
def student_t_df5_cdf(z):
 if not math.isfinite(z):return.5
 u=z/math.sqrt(5.);c=u*u;a=1.+c;b=.5+(math.atan(u)+u/a+(2./3.)*(u/(a*a)))/math.pi;return max(.0,min(1.,b))
def compute_unit_variance_student_t_cdf(z,df=4.):
 if not math.isfinite(z):return.5
 if df<=.0 or not math.isfinite(df)or df>=120.:return.5*(1.+math.erf(z/math.sqrt(2.)))
 c=max(2.05,float(df));d=z*math.sqrt(c/(c-2.))
 if abs(c-4.)<1e-6:return student_t_df4_cdf(d)
 if abs(c-5.)<1e-6:return student_t_df5_cdf(d)
 a=c-.5;b=48.*a*a;e=math.copysign(math.sqrt(a*math.log1p((d*d)/c)),d);f=e+(e**3+3.*e)/b;return max(.0,min(1.,.5*(1.+math.erf(f/math.sqrt(2.)))))
def compute_kemna_vorst_twap_sigma_rem(sigma_1h,tte_sec,window_sec=60.):
 d=max(1e-6,float(sigma_1h));w=max(1.,float(window_sec));c=max(.25,float(tte_sec));b=d/60.
 if c>=w:a=max(.1,c-2.*w/3.)
 else:a=(c*c*c)/(3.*w*w)
 return b*math.sqrt(a)
def should_suppress_final60s_twap_salvage(*,side,strike_open,current_spot,twap_locked_mean,tte_sec,sigma_1h,twap_locked_weight=None,z_lock_floor=1.25,window_sec=60.):
 w=max(1.,float(window_sec));h=float(tte_sec)
 if(not(.0<h<w)or strike_open<=.0 or current_spot<=.0 or twap_locked_mean is None or float(twap_locked_mean)<=.0):return False,.0
 g=max(.0,min(1.,(w-h)/w));b=max(.0,min(g,float(twap_locked_weight)))if twap_locked_weight is not None else g
 if b<.15:return False,.0
 c=b*float(twap_locked_mean)+(1.-b)*float(current_spot);i=1. if str(side).upper()in("UP","BUY","YES")else-1.;a=i*(c-float(strike_open))/float(strike_open)
 if a<=.0:return False,round(a/1e-4,4)
 e=max(5e-5,compute_kemna_vorst_twap_sigma_rem(sigma_1h,h,window_sec=w));f=math.hypot(e,.00025);d=round(a/f,4);return(d>=float(z_lock_floor)),d
def read_shm_usd_anchor(asset,now_ts,max_age_sec=2.5):
 p=SHM_DIR/f"pm_fast_tick_{str(asset).upper()}.json"
 if not p.exists():return{"usd_spot":None,"twap_60s":None,"source":None}
 try:
  d=json.loads(p.read_text(encoding="utf-8"));f=float(d.get("timestamp_unix")or d.get("ts")or.0);e=now_ts-f
  if f<=.0 or e>max_age_sec or e<-1.5:return{"usd_spot":None,"twap_60s":None,"source":None}
  c=d.get("chainlink_proxy_spot");b=d.get("coinbase_spot");a=d.get("chainlink_twap_60s")
  if c and float(c)>0:return{"usd_spot":float(c),"twap_60s":float(a)if(a and float(a)>0)else None,"source":"shm_chainlink_proxy"}
  if b and float(b)>0:return{"usd_spot":float(b),"twap_60s":float(a)if(a and float(a)>0)else None,"source":"shm_coinbase_usd"}
 except Exception:pass
 return{"usd_spot":None,"twap_60s":None,"source":None}
def compute_exact_twap_lock_probability(*,asset,open_price,current_usd_spot,rem_seconds,now_ts,end_ts,spot_samples=(),shm_twap_60s=None,iv_annual=None,usd_direct_feed=False,authoritative_chainlink_ws=False,min_rem_seconds=8.,max_rem_seconds=45.,jump_vol_mult=1.35):
 if(not math.isfinite(open_price)or open_price<=.0 or not math.isfinite(current_usd_spot)or current_usd_spot<=.0 or not(min_rem_seconds<=rem_seconds<=max_rem_seconds)):return{"eligible":False,"reason":"OUT_OF_WINDOW_OR_INVALID_PRICES"}
 g=end_ts-60.;c=max(.0,min(60.,60.-rem_seconds));p=c/60.;m=sorted((float(ts),float(px))for ts,px in spot_samples if g<=float(ts)<=now_ts+.5 and float(px)>.0 and math.isfinite(float(px)));a=[]
 for ts,px in m:
  if a and abs(ts-a[-1][0])<1e-6:a[-1]=(ts,px)
  else:a.append((ts,px))
 if len(a)>=2:
  x,G=a[0];B,H=a[-1];r=min(2.,max(.0,x-g));t=min(2.,max(.0,now_ts-B));J=r*G+t*H;k=r+t;h=max(.0,(x-g)-r)+max(.0,(now_ts-B)-t)
  for M in range(len(a)-1):
   Q,O=a[M];R,P=a[M+1];N=max(.0,R-Q);A=min(N,6.);J+=.5*(O+P)*A;k+=A
   if N>6.:h+=N-6.
  e=(J/k)if k>.0 else(sum(px for _,px in a)/len(a));l=max(.0,min(1.,(c-h)/max(1.,c)));b=p*l
 elif(shm_twap_60s is not None and shm_twap_60s>.0 and math.isfinite(shm_twap_60s)and rem_seconds<=12.):e=float(shm_twap_60s);i=max(.0,(60.-2.*rem_seconds)/60.);b=p*i
 else:e=current_usd_spot;b=.0
 s=b*e+(1.-b)*current_usd_spot;q=current_usd_spot-open_price;f=s-open_price
 if q==.0 or f==.0 or(q>.0)!=(f>.0):return{"eligible":False,"reason":"WHIPSAW_SPLIT_ACROSS_STRIKE","mu_twap":round(s,6),"eff_alpha":round(b,4)}
 L="UP"if f>.0 else"DOWN";F=str(asset).upper();D=DEFAULT_ANNUAL_IV_FLOORS.get(F,.8);z=max(D,float(iv_annual or.0));E=(z*jump_vol_mult)/math.sqrt(SECONDS_PER_YEAR);w=1.-b;v=max(1,int(round(rem_seconds)));y=((v+1.)*(2.*v+1.))/(6.*v*v);n=w*current_usd_spot*E*math.sqrt(max(1.,rem_seconds)*y);o=1. if authoritative_chainlink_ws else(4.5 if usd_direct_feed else 8.5);j=current_usd_spot*(o/1e4);d=math.hypot(n,j)
 if d<=.0:return{"eligible":False,"reason":"ZERO_SIGMA"}
 C=abs(f)/d;I=student_t_df5_cdf(C);u=(abs(f)/open_price)*1e4;K=.9995 if authoritative_chainlink_ws else.996;return{"eligible":True,"side":L,"open_price":open_price,"current_usd_spot":round(current_usd_spot,6),"banked_mean":round(e,6),"mu_twap":round(s,6),"eff_alpha":round(b,4),"rem_seconds":round(rem_seconds,2),"sigma_total_usd":round(d,6),"z_lock":round(C,4),"p_lock":round(min(K,I),4),"cushion_bps":round(u,2),"basis_bps_floor":o,"samples_in_window":len(a)}
# ======================================================================================
# [10/16] MODULE: src/polymarket_research/tradfi_sports_zero_fee_engine.py
# PURPOSE: Zero-Fee Pyth Commodities/Metals/Equities (CM_B3/B2/U1), B4 Wick Lock, NBA Polish-Middle (SP1) & NegRisk (NR0)
# ======================================================================================

Z0=isinstance;Z5=Exception
import json;import logging;import math;import re;import time;import urllib.parse;import urllib.request;from dataclasses import dataclass,field;from datetime import datetime,timedelta,timezone;from typing import Any,Dict,List,Optional,Tuple;from zoneinfo import ZoneInfo;from src.polymarket_research.barrier_onetouch_svi_engine import(_KNOWN_BARRIER_CANCEL_TAGS,_b3_row_tz_tag,_is_barrier_row_blocked,detect_barrier_monotonicity_boxes,first_passage_touch_prob,parse_barrier_direction,parse_strike_from_text);from src.polymarket_research.riskless_protocol_v2_expansion import(get_us_eastern_tz,is_conditional_negrisk_missing_catchall);logger=logging.getLogger("TradFiSportsZeroFee");NY_TZ=get_us_eastern_tz();PYTH_ASSET_CONFIG={"WTI":("CL=F","CME_23H",True,.0045,.32),"NG":("NG=F","CME_23H",True,.006,.48),"GC":("GC=F","CME_23H",True,.002,.2),"SI":("SI=F","CME_23H",True,.003,.32),"XAUUSD":("GC=F","CME_23H",False,.015,.2),"XAGUSD":("SI=F","CME_23H",False,.02,.32),"SPY":("SPY","EQUITY_RTH",True,.0015,.18),"NVDA":("NVDA","EQUITY_RTH",True,.0015,.42),"AMZN":("AMZN","EQUITY_RTH",True,.0015,.34),"GOOGL":("GOOGL","EQUITY_RTH",True,.0015,.34),"MSFT":("MSFT","EQUITY_RTH",True,.0015,.3),"META":("META","EQUITY_RTH",True,.0015,.38),"AAPL":("AAPL","EQUITY_RTH",True,.0015,.28),"TSLA":("TSLA","EQUITY_RTH",True,.0015,.52),"COIN":("COIN","EQUITY_RTH",True,.002,.65),"HOOD":("HOOD","EQUITY_RTH",True,.002,.58),"PLTR":("PLTR","EQUITY_RTH",True,.002,.55)};PYTH_HIT_SERIES=(("WTI","MONTH","crude-oil-cl-hit"),("WTI","WEEK","wti-crude-oil-hit-price-weekly"),("NG","WEEK","natural-gas-hit-price-weekly"),("XAUUSD","MONTH","xauusd-hit-month"),("XAUUSD","WEEK","gold-hit-price-weekly"),("GC","MONTH","what-will-gold-gc-hit"),("XAGUSD","MONTH","xagusd-hit-month"),("XAGUSD","WEEK","silver-hit-price-weekly"),("SI","MONTH","what-will-silver-si-hit"),("SPY","MONTH","spy-hit-month"),("SPY","WEEK","spy-hit-price-weekly"),("NVDA","MONTH","nvidia-hit-price-monthly"),("NVDA","WEEK","nvidia-hit-price-weekly"),("AMZN","WEEK","amazon-hit-price-weekly"),("GOOGL","WEEK","google-hit-price-weekly"),("MSFT","WEEK","microsoft-hit-price-weekly"),("META","WEEK","meta-hit-price-weekly"),("AAPL","WEEK","apple-hit-price-weekly"),("TSLA","WEEK","tesla-hit-price-weekly"),("COIN","MONTH","coin-hit-month"),("HOOD","MONTH","hood-hit-month"),("PLTR","WEEK","palantir-hit-price-weekly"));PYTH_CLOSE_SERIES=(("SPY","spy-daily-close-uo"),("WTI","wti-daily-close-uo"),("MSFT","msft-multi-strikes-weekly"),("NVDA","nvda-multi-strikes-weekly"),("AAPL","aapl-multi-strikes-weekly"),("TSLA","tsla-multi-strikes-weekly"),("AMZN","amzn-multi-strikes-weekly"),("GOOGL","googl-multi-strikes-weekly"),("META","meta-multi-strikes-weekly"),("COIN","coin-multi-strikes-weekly"),("HOOD","hood-multi-strikes-weekly"),("PLTR","pltr-multi-strikes-weekly"),("NVDA","nvda-above-on-daily"),("TSLA","tsla-above-on-daily"),("AAPL","aapl-above-on-daily"),("MSFT","msft-above-on-daily"),("AMZN","amzn-above-on-daily"),("GOOGL","googl-above-on-daily"),("META","meta-above-on-daily"),("PLTR","pltr-above-on-daily"));NBA_SERIES_SLUGS=("nba-2026",);MULTI_SPORT_CORRIDOR_SERIES=(("NBA","nba-2026"),("NFL","nfl-2026"),("CFB","cfb-2026"),("NHL","nhl-2026"));ZERO_FEE_NEGRISK_SERIES=("elon-tweets","elon-tweets-48h","trump-truth-social","fomc","fed-3-parlay","bank-of-japan","bank-of-canada-decision","reserve-bank-of-australia-decision","reserve-bank-of-new-zealand-decision","us-gas-price-daily","best-ai-company","chinese-ai-1");_SPREAD_FAV_RE=re.compile(r"Spread:\s*(.+?)\s*\(\s*([-+]?\d+(?:\.\d+)?)\s*\)",re.IGNORECASE);_FEE_TYPE_FALLBACK_RATES={"sports_fees_nfl_cfb_oct26":(.03,1.),"sports_fees_v2":(.03,1.),"sports_fees_v3":(.05,1.),"crypto_fees_v2":(.07,1.),"crypto_15_min":(.25,2.),"politics_fees":(.04,1.),"weather_fees":(.05,1.),"weather_fees_v2":(.05,1.),"culture_fees":(.05,1.),"economics_fees":(.05,1.),"finance_prices_fees":(.04,1.),"tech_fees":(.04,1.),"mentions_fees":(.04,1.),"general_fees":(.05,1.)}
def _extract_market_fee_rate(m):
 b=str(m.get("feeType")or"").strip().lower()
 if b=="zero_fees"or m.get("feesEnabled")is False:return.0,1.
 a=m.get("feeSchedule")
 if Z0(a,str):
  try:a=json.loads(a)
  except Z5:a=None
 if Z0(a,dict)and"rate"in a and a.get("rate")is not None:
  c=float(a.get("rate")or.0)
  if c<=.0:return.0,1.
  return c,float(a.get("exponent")or 1.)
 if b in _FEE_TYPE_FALLBACK_RATES:return _FEE_TYPE_FALLBACK_RATES[b]
 if m.get("feeRate")is not None or m.get("feeRateBps")is not None or m.get("fee_rate_bps")is not None:
  if m.get("feeRate")is not None:f=float(m.get("feeRate")or.0);d=(f/1e4 if f>=1. else f)
  else:g=float(m.get("feeRateBps")if m.get("feeRateBps")is not None else(m.get("fee_rate_bps")or.0));d=g/1e4
  if d>.0:return d,float(m.get("feeExponent")or m.get("fee_exponent")or 1.)
 if m.get("takerBaseFee")is not None:
  e=float(m.get("takerBaseFee")or.0)
  if.0<e<1e3:return e/1e4,float(m.get("feeExponent")or m.get("fee_exponent")or 1.)
 if m.get("feesEnabled")is True:return.05,1.
 return.0,1.
def _net_unit_ask(px,fee_rate=.0,fee_exponent=1.):
 p=float(px);r=float(fee_rate or.0)
 if r<=.0 or p<=.0 or p>=1.:return p
 a=r*((p*(1.-p))**float(fee_exponent or 1.));h=min(.5,max(.0,a/p));return p/(1.-h)
def _parse_clob_tokens(m):
 a=m.get("clobTokenIds")
 if Z0(a,str):
  try:a=json.loads(a)
  except Z5:a=None
 if Z0(a,list)and len(a)>=2 and a[0]and a[1]:return str(a[0]),str(a[1])
 return None
def _parse_iso_ts(raw_iso):
 s=str(raw_iso or"").strip()
 if not s:return None
 try:
  a=datetime.fromisoformat(s.replace("Z","+00:00"))
  if a.tzinfo is None:a=a.replace(tzinfo=timezone.utc)
  return a.timestamp()
 except Z5:return None
@dataclass
class PythBarrierRungSpec:event_id:str;market_id:str;condition_id:str;asset:str;horizon_group:str;series_slug:str;question:str;strike:float;direction:str;yes_token:str;no_token:str;start_ts:float;end_ts:float;fee_rate:float=.0;fee_exponent:float=1.;neg_risk:bool=False;uma_resolution_status:str="";neg_risk_augmented:bool=False;is_other_outcome:bool=False;is_placeholder_outcome:bool=False;neg_risk_market_id:str="";cancel_rule_tag:str="";tz_tag:str="UNSPECIFIED";oracle_feed:str="";desc_rule_sig:str="";description:str="";event_title:str=""
@dataclass
class PythCloseRungSpec:event_id:str;market_id:str;condition_id:str;asset:str;series_slug:str;question:str;strike:float;is_downward:bool;yes_token:str;no_token:str;end_ts:float;fee_rate:float=.0;fee_exponent:float=1.;neg_risk:bool=False;uma_resolution_status:str="";neg_risk_augmented:bool=False;is_other_outcome:bool=False;is_placeholder_outcome:bool=False;neg_risk_market_id:str="";cancel_rule_tag:str="";tz_tag:str="UNSPECIFIED";oracle_feed:str="";desc_rule_sig:str="";description:str="";event_title:str=""
@dataclass
class NbaOutcomeLeg:market_id:str;condition_id:str;market_type:str;token_id:str;opp_token_id:str;side_index:int;side_label:str;display_label:str;relation:str;threshold:float;fee_rate:float=.0;fee_exponent:float=1.
@dataclass
class NbaGameSpec:event_id:str;slug:str;title:str;team_a:str;team_b:str;tipoff_ts:float;settle_est_ts:float;margin_legs:List[NbaOutcomeLeg]=field(default_factory=list);total_legs:List[NbaOutcomeLeg]=field(default_factory=list)
@dataclass
class ZeroFeeNegRiskSlateSpec:event_id:str;series_slug:str;title:str;end_ts:float;brackets:List[Dict[str,Any]];neg_risk_augmented:bool=False
def compute_effective_trading_hours(start_ts,end_ts,session_class="EQUITY_RTH"):
 if end_ts<=start_ts:return.0
 g=datetime.fromtimestamp(start_ts,tz=NY_TZ);f=datetime.fromtimestamp(end_ts,tz=NY_TZ);b=g.date();e=f.date();d=.0
 while b<=e:
  h=b.weekday();a=datetime(b.year,b.month,b.day,0,0,tzinfo=NY_TZ);c=[]
  if session_class=="EQUITY_RTH":
   if h<5:c.append((a.replace(hour=9,minute=30),a.replace(hour=16,minute=0)))
  else:
   if h<4:c.append((a,a.replace(hour=17,minute=0)));c.append((a.replace(hour=18,minute=0),a+timedelta(days=1)))
   elif h==4:c.append((a,a.replace(hour=17,minute=0)))
   elif h==6:c.append((a.replace(hour=18,minute=0),a+timedelta(days=1)))
  for k,l in c:
   j=max(start_ts,k.timestamp());i=min(end_ts,l.timestamp())
   if i>j:d+=i-j
  b+=timedelta(days=1)
 return d/3600.
def is_same_continuous_session(now_ts,end_ts,session_class="EQUITY_RTH"):
 if end_ts<=now_ts:return False
 e=compute_effective_trading_hours(now_ts,end_ts,session_class)
 if e<=.0:return False
 if session_class=="EQUITY_RTH":
  a=datetime.fromtimestamp(now_ts,tz=NY_TZ);b=datetime.fromtimestamp(end_ts,tz=NY_TZ)
  if a.weekday()>=5 or a.date()!=b.date():return False
  c=a.hour*60+a.minute+(a.second+a.microsecond/1e6)/60.;f=b.hour*60+b.minute+(b.second+b.microsecond/1e6)/60.;return(9*60+30)<=c<(16*60)and c<f<=(16*60)
 d=(end_ts-now_ts)/3600.;return d<=4. and e>=.98*d
_MONTH_NAME_MAP={"january":1,"february":2,"march":3,"april":4,"may":5,"june":6,"july":7,"august":8,"september":9,"october":10,"november":11,"december":12};_NAMED_WEEK_RE=re.compile(r"(?:week\s+of|trading\s+session\s+of)\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})\b(?:,?\s*(\d{4})\b)?",re.IGNORECASE);_NAMED_MONTH_RE=re.compile(r"(?:\bin\s+|trading\s+session\s+of\s+)(january|february|march|april|may|june|july|august|september|october|november|december)(?:\s+(\d{4}))?(?:\?|\b)",re.IGNORECASE)
def infer_named_period_start_ts(question,desc,end_ts):
 d=f"{question} {desc}";b=datetime.fromtimestamp(max(.0,float(end_ts)-5*86400.),tz=NY_TZ).year;a=_NAMED_WEEK_RE.search(d)
 if a:
  f=_MONTH_NAME_MAP[a.group(1).lower()];h=int(a.group(2));g=int(a.group(3))if a.group(3)else b
  try:e=datetime(g,f,h,0,0,tzinfo=NY_TZ);return(e-timedelta(hours=6 if e.weekday()==0 else 0)).timestamp()
  except ValueError:return.0
 c=_NAMED_MONTH_RE.search(d)
 if c:
  f=_MONTH_NAME_MAP[c.group(1).lower()];g=int(c.group(2))if c.group(2)else b
  try:return datetime(g,f,1,0,0,tzinfo=NY_TZ).timestamp()
  except ValueError:return.0
 return.0
def _pyth_ev_or_mkt_blocked(obj):return(any(obj.get(k)is True for k in("closed","archived","negRiskAugmented","neg_risk_augmented","negRiskOther","is_other_outcome","isPlaceholder","is_placeholder_outcome"))or any(obj.get(k)is False for k in("active","enableOrderBook","enable_order_book","acceptingOrders","accepting_orders"))or str(obj.get("id")or"").strip()in{"6707502","6707503"}or str(obj.get("umaResolutionStatus")or obj.get("uma_resolution_status")or"").strip().lower()=="disputed")
def parse_pyth_hit_event(ev,asset,horizon_group,series_slug):
 if _pyth_ev_or_mkt_blocked(ev):return[]
 s=ev.get("markets")or[];o=str(ev.get("id")or"");b=_parse_iso_ts(ev.get("startDate")or ev.get("createdAt"))or(time.time()-86400.);n=_parse_iso_ts(ev.get("endDate"));t=[]
 for m in s:
  if _pyth_ev_or_mkt_blocked(m):continue
  i,k=_extract_market_fee_rate(m);l=_parse_clob_tokens(m)
  if not l:continue
  h=str(m.get("description")or ev.get("description")or"").lower()
  if"pyth"not in h and"trading session"not in h and"regular trading hours"not in h:continue
  q=str(m.get("question")or"");r=str(m.get("groupItemTitle")or"");d=parse_barrier_direction(q,r)
  if not d:continue
  f=parse_strike_from_text(q,r)
  if not f or f<=.0:continue
  c=_parse_iso_ts(m.get("endDate"))or n;a=_parse_iso_ts(m.get("startDate")or m.get("createdAt"))or b
  if not c:continue
  p=60. if(a>b+3e2 or"creation of this market"in h)else.0;e=infer_named_period_start_ts(f"{q} {ev.get('title')or''}",h,float(c));j=max(b,e,min(float(c)-60.,float(a)+p));t.append(PythBarrierRungSpec(event_id=o,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),asset=asset.upper(),horizon_group=horizon_group.upper(),series_slug=series_slug,question=q or r,strike=float(f),direction=d,yes_token=l[0],no_token=l[1],start_ts=float(j),end_ts=float(c),fee_rate=i,fee_exponent=k))
 try:from src.polymarket_research.r3_pure_r0_models import b3_enrich_pyth_rungs as g;return g(ev,t)
 except ImportError:return[]
def parse_pyth_close_event(ev,asset,series_slug):
 if _pyth_ev_or_mkt_blocked(ev):return[]
 try:from src.polymarket_research.r3_pure_r0_models import b3_enrich_pyth_rungs as c,b3_parse_pyth_close_direction as a
 except ImportError:return[]
 p=ev.get("markets")or[];l=str(ev.get("id")or"");k=_parse_iso_ts(ev.get("endDate"));j=[]
 for m in p:
  if _pyth_ev_or_mkt_blocked(m):continue
  e,f=_extract_market_fee_rate(m);i=_parse_clob_tokens(m)
  if not i:continue
  o=str(m.get("description")or ev.get("description")or"").lower()
  if"pyth"not in o:continue
  q=str(m.get("question")or"");n=str(m.get("groupItemTitle")or"");h=a(q,n)
  if not h:continue
  g=h=="DOWN";b=parse_strike_from_text(q,n);d=_parse_iso_ts(m.get("endDate"))or k
  if not d or not b or b<=.0:continue
  j.append(PythCloseRungSpec(event_id=l,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),asset=asset.upper(),series_slug=series_slug,question=q or n,strike=float(b),is_downward=g,yes_token=i[0],no_token=i[1],end_ts=float(d),fee_rate=e,fee_exponent=f))
 j=c(ev,j,is_close=True);j.sort(key=lambda r:r.strike);return j
_TRADFI_PYTH_ALIASES={"GOLD":"XAU","GC=F":"XAU","SILVER":"XAG","SI=F":"XAG","BTC":"BTC","ETH":"ETH","SOL":"SOL","XRP":"XRP","BNB":"BNB","DOGE":"DOGE","SPY":"SPY","QQQ":"QQQ","NVDA":"NVDA","TSLA":"TSLA","AAPL":"AAPL","MSFT":"MSFT","AMZN":"AMZN","GOOGL":"GOOGL","META":"META","NFLX":"NFLX","COIN":"COIN","XAU":"XAU","XAG":"XAG"}
def _extract_polybolt_spot_sample(chainlink_stream,sym,now_ts,max_age_sec):
 if chainlink_stream is None or not sym or not hasattr(chainlink_stream,"get_latest_spot"):return None
 try:a=chainlink_stream.get_latest_spot(sym,now_ts=now_ts,max_age_sec=max_age_sec)
 except TypeError:
  try:a=chainlink_stream.get_latest_spot(sym)
  except Z5:return None
 except Z5:return None
 if a is None:return None
 if Z0(a,(tuple,list))and len(a)>=2:c,b=float(a[0]or.0),float(a[1]or now_ts)
 elif Z0(a,dict):c=float(a.get("price")or a.get("spot")or.0);b=float(a.get("ts")or a.get("rx_ts")or now_ts)
 elif Z0(a,(int,float))and not Z0(a,bool):c,b=float(a),now_ts
 else:return None
 if c<=.0 or(now_ts-b)>max_age_sec:return None
 return c,b
def fetch_pyth_intraday_or_spot_sync(asset,yahoo_symbol="",vol_floor_annual=.25,*,pyth_stream=None,chainlink_stream=None,cached_yahoo=None,yahoo_ttl_sec=90.,use_pyth_hermes=True,max_spot_age_sec=4.,timeout=2.,now_ts=None,session=None):
 import os;x=float(now_ts if now_ts is not None else time.time());t=str(os.environ.get("DOMINUS_NETWORK_MODE")or"").strip().lower()=="offline";o=str(asset or"").strip().upper();e=_TRADFI_PYTH_ALIASES.get(o)or _TRADFI_PYTH_ALIASES.get(str(yahoo_symbol or"").strip().upper(),"");b=None
 if Z0(cached_yahoo,dict)and cached_yahoo.get("spot"):
  if(x-float(cached_yahoo.get("yahoo_fetched_ts")or cached_yahoo.get("fetched_ts")or.0))<=max(1.,float(yahoo_ttl_sec)):b=cached_yahoo
 if b is None and yahoo_symbol and not t:b=fetch_yahoo_1m_intraday_sync(yahoo_symbol,vol_floor_annual=vol_floor_annual,timeout=max(2.,float(timeout)))
 a=None
 if e and pyth_stream is not None and hasattr(pyth_stream,"get_latest"):
  try:
   q=pyth_stream.get_latest(e,max_age_sec=max_spot_age_sec)
   if Z0(q,dict)and float(q.get("price")or.0)>.0:a=q
  except Z5:a=None
 f=_extract_polybolt_spot_sample(chainlink_stream,e or o,x,max_spot_age_sec)
 if a is None and e and use_pyth_hermes and not t:
  try:
   from src.polymarket_research.riskless_fast_feeds import PYTH_FEED_IDS as w,fetch_pyth_hermes_latest_sync as m
   if e in w:
    r=m([e],timeout=timeout,session=session)
    if Z0(r,dict)and Z0(r.get(e),dict):
     v=r[e]
     if float(v.get("price")or.0)>.0:a=v
  except Z5:a=None
 k=float(a["price"])if Z0(a,dict)and float(a.get("price")or.0)>.0 else None;l=float(a.get("conf")or.0)if Z0(a,dict)else.0;p=float(a.get("rx_ts")or a.get("publish_time")or x)if Z0(a,dict)else.0;h=float(f[0])if f is not None else None;j=float(f[1])if f is not None else.0;n=float(b["spot"])if Z0(b,dict)and float(b.get("spot")or.0)>.0 else None;s=float(b.get("yahoo_fetched_ts")or b.get("fetched_ts")or.0)if Z0(b,dict)else.0;d=None;c=.0;i=x;g=""
 if k is not None and h is not None:
  if j>p+.5:d,c,i,g=h,l,j,"polybolt_price_equity"
  else:d,c,i,g=k,l,p,str(a.get("source")or"pyth_hermes")
 elif k is not None:d,c,i,g=k,l,p,str(a.get("source")or"pyth_hermes")
 elif h is not None:d,c,i,g=h,.0,j,"polybolt_price_equity"
 elif n is not None:d,c,i,g=n,.0,s or x,"yahoo_1m_fallback"
 if d is None or d<=.0:return None
 u=max(float(vol_floor_annual),float((b or{}).get("sigma_session")or vol_floor_annual));return{"spot":float(d),"sigma_session":round(u,4),"bars":list((b or{}).get("bars")or[]),"fetched_ts":float(i),"yahoo_fetched_ts":float(s),"spot_source":g,"conf":float(c),"conf_bps":round(1e4*c/d,2)if c>.0 else.0,"pyth_spot":k,"polybolt_spot":h,"yahoo_spot":n}
def fetch_yahoo_1m_intraday_sync(yahoo_symbol,vol_floor_annual=.25,timeout=6.):
 v=f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(yahoo_symbol)}?interval=1m&range=5d"
 try:
  t=urllib.request.Request(v,headers={"User-Agent":"Mozilla/5.0"});s=json.loads(urllib.request.urlopen(t,timeout=timeout).read().decode("utf-8"));m=((s.get("chart")or{}).get("result")or[None])[0]or{};q=m.get("meta")or{};f=float(q.get("regularMarketPrice")or.0);n=m.get("timestamp")or[];x=(((m.get("indicators")or{}).get("quote")or[None])[0])or{};j=x.get("high")or[];k=x.get("low")or[];h=x.get("close")or[];d=time.time();a=[]
  for g,u in enumerate(n):
   if g>=len(j)or g>=len(k)or g>=len(h):continue
   y,z,w=j[g],k[g],h[g]
   if y is None or z is None or w is None:continue
   l=int(u)
   if l+60<=d and float(w)>0:a.append((l,float(y),float(z),float(w)))
  if f<=.0 and a:f=a[-1][3]
  if f<=.0:return None
  b=[]
  for i in range(max(1,len(a)-390),len(a)):
   p=a[i][0]-a[i-1][0]
   if 45<=p<=180 and a[i-1][3]>0:r=math.log(a[i][3]/a[i-1][3]);b.append(r*r)
  if len(b)>=20:o=sum(b)/len(b);e=math.sqrt(o*98280.)
  else:e=vol_floor_annual
  c=max(vol_floor_annual,min(2.,e*1.1));return{"spot":f,"sigma_session":round(c,4),"bars":a,"fetched_ts":d}
 except Z5:return None
def window_extremes_from_bars(bars,start_ts,end_ts):
 a=[b for b in bars if start_ts<=float(b[0])<=end_ts]
 if not a:return None
 return max(b[1]for b in a),min(b[2]for b in a)
def _pyth_box_pair_ok(row_yes,row_no,require_identity,*,is_close_no=False):
 if _is_barrier_row_blocked(row_yes)or _is_barrier_row_blocked(row_no):return False
 a,g=bool(row_yes.get("neg_risk",False)),bool(row_no.get("neg_risk",False));m=str(row_yes.get("cancel_rule_tag")or"").strip().upper();l=str(row_no.get("cancel_rule_tag")or"").strip().upper()
 if(m and m not in _KNOWN_BARRIER_CANCEL_TAGS)or(l and l not in _KNOWN_BARRIER_CANCEL_TAGS):return False
 j=m or("NEGRISK_NO"if a else"50_50");n=l or("NEGRISK_NO"if g else"50_50")
 if a!=g or j!=n or j in{"CANCEL_RESOLVES_NEITHER","VOID_REFUND","DIVERGENT"}or(not a and j not in{"50_50","ATOMIC_COHORT"}):return False
 c=str(row_yes.get("neg_risk_market_id")or"").strip();h=str(row_no.get("neg_risk_market_id")or"").strip()
 if c!=h or(a and not c and j!="ATOMIC_COHORT"):return False
 f=str(row_yes.get("event_id")or"").strip();i=str(row_no.get("event_id")or"").strip()
 if not a and j!="ATOMIC_COHORT"and(f!=i or(not f and(m or l or"event_id"in row_yes or"event_id"in row_no))):return False
 e,d=_b3_row_tz_tag(row_yes),_b3_row_tz_tag(row_no)
 if e.startswith("CONFLICTING_TZ")or d.startswith("CONFLICTING_TZ")or((e or d)and e!=d):return False
 if require_identity and any(not str(o.get(k)or"").strip()for o in(row_yes,row_no)for k in("event_id","asset","cancel_rule_tag")):return False
 try:from src.polymarket_research.r3_pure_r0_models import b3_rows_rule_compatible as b;return bool(b(row_yes,row_no,require_identity,is_close_no=is_close_no))
 except ImportError:return False
def detect_pyth_calendar_inclusion_boxes(quote_rows,max_box_cost_net=.994,now_ts=None,*,require_identity=False):
 o=float(now_ts if now_ts is not None else time.time());k={}
 for q in quote_rows:
  if _is_barrier_row_blocked(q)or float(q.get("start_ts",.0))>o:continue
  k.setdefault((str(q["asset"]),str(q["direction"]),round(float(q["strike"]),4)),[]).append(q)
 l=[]
 for(n,a,d),p in k.items():
  if len(p)<2:continue
  e=sorted(p,key=lambda x:float(x["end_ts"]))
  for i in range(len(e)):
   for j in range(i+1,len(e)):
    h,g=e[i],e[j]
    if float(g["end_ts"])-float(h["end_ts"])<3600.:continue
    if float(g["start_ts"])>float(h["start_ts"])+1e-6:continue
    if not _pyth_box_pair_ok(g,h,require_identity):continue
    b=h.get("ask_no");c=g.get("ask_yes")
    if b is None or c is None:continue
    f=round(float(b)+float(c),4);m=round(_net_unit_ask(float(b),float(h.get("fee_rate",.0)),float(h.get("fee_exponent",1.)))+_net_unit_ask(float(c),float(g.get("fee_rate",.0)),float(g.get("fee_exponent",1.))),4)
    if m<=max_box_cost_net:l.append({"box_kind":"PYTH_CALENDAR_INCLUSION","asset":n,"direction":a,"strike":d,"box_cost_net":m,"box_cost_gross":f,"yes_row":g,"no_row":h,"close_ts":float(g["end_ts"]),"label":f"NO_SHORT({a} {d}) + YES_LONG({a} {d})"})
 l.sort(key=lambda x:float(x["box_cost_net"]));return l
def detect_pyth_close_vs_hit_boxes(close_rows,hit_rows,now_ts,max_box_cost_net=.994,*,require_identity=False):
 e=[]
 for c in close_rows:
  if _is_barrier_row_blocked(c)or c.get("is_downward")or c.get("ask_no")is None:continue
  d=float(c["end_ts"]);g=float(c["strike"])
  for b in hit_rows:
   if(_is_barrier_row_blocked(b)or b["asset"]!=c["asset"]or b["direction"]!="UP"or b.get("ask_yes")is None):continue
   h=float(b["strike"])
   if h>g+1e-6:continue
   if not(float(b["start_ts"])<=now_ts and now_ts<d<=float(b["end_ts"])):continue
   if not _pyth_box_pair_ok(b,c,require_identity,is_close_no=True):continue
   a=round(float(c["ask_no"])+float(b["ask_yes"]),4);f=round(_net_unit_ask(float(c["ask_no"]),float(c.get("fee_rate",.0)),float(c.get("fee_exponent",1.)))+_net_unit_ask(float(b["ask_yes"]),float(b.get("fee_rate",.0)),float(b.get("fee_exponent",1.))),4)
   if f<=max_box_cost_net:e.append({"box_kind":"PYTH_CLOSE_VS_HIT","asset":str(c["asset"]),"strike_hit":h,"strike_close":g,"box_cost_net":f,"box_cost_gross":a,"yes_row":b,"no_row":c,"close_ts":max(d,float(b["end_ts"])),"label":f"NO(Close>{g:g}) + YES(Hit>={h:g})"})
 e.sort(key=lambda x:float(x["box_cost_net"]));return e
def evaluate_pyth_session_barrier_no_lock(spot,strike,direction,eff_session_hours,sigma_session,basis_buffer_frac):
 if spot<=.0 or strike<=.0 or eff_session_hours<=.0:return{"p_touch":1.,"p_no":.0}
 if direction=="UP":
  a=spot*(1.+basis_buffer_frac)
  if a>=strike:return{"p_touch":1.,"p_no":.0}
 else:
  a=spot*(1.-basis_buffer_frac)
  if a<=strike:return{"p_touch":1.,"p_no":.0}
 b=(eff_session_hours/1638.)*(365.25*86400.);c=first_passage_touch_prob(spot=a,strike=strike,tte_seconds=b,iv_annual=sigma_session,direction=direction,wick_vol_multiplier=1.15);return{"p_touch":round(c,5),"p_no":round(1.-c,5)}
def evaluate_pyth_session_close_lock(spot,strike,is_downward,eff_session_hours,sigma_session,basis_buffer_frac):
 if spot<=.0 or strike<=.0 or eff_session_hours<=.0:return{"eligible":False,"side":"YES","p_lock":.5,"z_session":.0}
 a=spot>strike;b=spot*(1.-basis_buffer_frac if a else 1.+basis_buffer_frac)
 if(a and b<=strike)or((not a)and b>=strike):return{"eligible":False,"side":"YES","p_lock":.5,"z_session":.0}
 g=max(1e-6,eff_session_hours/1638.);f=max(.0012,sigma_session*math.sqrt(g));z=abs(math.log(b/strike))/f;d=.5*(1.+math.erf(z/math.sqrt(2.)));e=.5+math.atan(z)/math.pi;c=min(.994,.85*d+.15*e)
 if is_downward:h="NO"if a else"YES"
 else:h="YES"if a else"NO"
 return{"eligible":bool(z>=2.15 and c>=.955),"side":h,"p_lock":round(c,4),"z_session":round(z,3)}
def _norm_team(name):return re.sub(r"\s+"," ",str(name or"").strip()).lower()
def _is_half_integer(val):a=abs(float(val))*2.;return abs(a-round(a))<1e-4 and(int(round(a))%2==1)
def parse_nba_zero_fee_event(ev,now_ts=None):
 A=float(now_ts if now_ts is not None else time.time())
 if ev.get("closed")or ev.get("archived"):return None
 x=ev.get("markets")or[]
 if len(x)<3:return None
 c=None;u,t=.0,1.
 for m in x:
  if str(m.get("sportsMarketType")or"").strip().lower()=="moneyline"and not m.get("closed"):
   if _parse_clob_tokens(m):u,t=_extract_market_fee_rate(m);c=m;break
 if c is None:return None
 a=c.get("outcomes")
 if Z0(a,str):
  try:a=json.loads(a)
  except Z5:a=None
 if not Z0(a,list)or len(a)<2:return None
 i=str(a[0]).strip();j=str(a[1]).strip();l,n=_norm_team(i),_norm_team(j)
 if not l or not n or l==n:return None
 f=_parse_clob_tokens(c);assert f is not None;s=_parse_iso_ts(c.get("gameStartTime")or ev.get("endDate"))or(A+7200.)
 if A>s+6.*3600.:return None
 p=max(s+3.25*3600.,A+1800.);b=[NbaOutcomeLeg(market_id=str(c.get("id")or""),condition_id=str(c.get("conditionId")or""),market_type="moneyline",token_id=f[0],opp_token_id=f[1],side_index=0,side_label="YES",display_label=f"{i} ML",relation="GT",threshold=.0,fee_rate=u,fee_exponent=t),NbaOutcomeLeg(market_id=str(c.get("id")or""),condition_id=str(c.get("conditionId")or""),market_type="moneyline",token_id=f[1],opp_token_id=f[0],side_index=1,side_label="NO",display_label=f"{j} ML",relation="LT",threshold=.0,fee_rate=u,fee_exponent=t)];e=[]
 for m in x:
  if m.get("closed")or m.get("archived"):continue
  B=str(m.get("sportsMarketType")or"").strip().lower()
  if B not in("spreads","totals"):continue
  D,C=_extract_market_fee_rate(m);d=_parse_clob_tokens(m)
  if not d:continue
  k=m.get("outcomes")
  if Z0(k,str):
   try:k=json.loads(k)
   except Z5:k=None
  if not Z0(k,list)or len(k)<2:continue
  v=str(m.get("question")or"")
  if any(E in v.lower()for E in("1h ","2h ","1q ","2q ","3q ","4q ","half","quarter")):continue
  if B=="spreads":
   w=_SPREAD_FAV_RE.search(v)
   if not w:continue
   q=_norm_team(w.group(1));o=float(w.group(2))
   if o>=.0 or not _is_half_integer(o):continue
   g=abs(o);y,z=_norm_team(k[0]),_norm_team(k[1])
   if q==l and y==l and z==n:b.append(NbaOutcomeLeg(str(m.get("id")or""),str(m.get("conditionId")or""),"spreads",d[0],d[1],0,"YES",f"{i} -{g:g}","GT",g,D,C));b.append(NbaOutcomeLeg(str(m.get("id")or""),str(m.get("conditionId")or""),"spreads",d[1],d[0],1,"NO",f"{j} +{g:g}","LT",g,D,C))
   elif q==n and y==n and z==l:b.append(NbaOutcomeLeg(str(m.get("id")or""),str(m.get("conditionId")or""),"spreads",d[0],d[1],0,"YES",f"{j} -{g:g}","LT",-g,D,C));b.append(NbaOutcomeLeg(str(m.get("id")or""),str(m.get("conditionId")or""),"spreads",d[1],d[0],1,"NO",f"{i} +{g:g}","GT",-g,D,C))
  elif B=="totals":
   r=m.get("line")
   if r is None:continue
   h=float(r)
   if h<=50. or not _is_half_integer(h):continue
   if _norm_team(k[0])=="over"and _norm_team(k[1])=="under":e.append(NbaOutcomeLeg(str(m.get("id")or""),str(m.get("conditionId")or""),"totals",d[0],d[1],0,"YES",f"Over {h:g}","OVER",h,D,C));e.append(NbaOutcomeLeg(str(m.get("id")or""),str(m.get("conditionId")or""),"totals",d[1],d[0],1,"NO",f"Under {h:g}","UNDER",h,D,C))
 return NbaGameSpec(event_id=str(ev.get("id")or""),slug=str(ev.get("slug")or""),title=str(ev.get("title")or f"{i} vs. {j}"),team_a=i,team_b=j,tipoff_ts=s,settle_est_ts=p,margin_legs=b,total_legs=e)
def detect_nba_dominance_boxes(spec,best_asks_by_token,max_box_cost_net=1.2):
 a=[];h=[lg for lg in spec.margin_legs if lg.relation=="GT"and lg.token_id in best_asks_by_token];i=[lg for lg in spec.margin_legs if lg.relation=="LT"and lg.token_id in best_asks_by_token]
 for c in h:
  m=float(best_asks_by_token[c.token_id])
  if not(.01<=m<=.99):continue
  q=_net_unit_ask(m,c.fee_rate,c.fee_exponent)
  for d in i:
   if c.market_id==d.market_id or c.threshold>=d.threshold-1e-6:continue
   n=float(best_asks_by_token[d.token_id])
   if not(.01<=n<=.99):continue
   b=round(m+n,4);g=round(q+_net_unit_ask(n,d.fee_rate,d.fee_exponent),4)
   if g<=max_box_cost_net:j=round(d.threshold-c.threshold,1);a.append({"box_kind":"NBA_POLISH_MIDDLE"if("ML"in c.display_label or"ML"in d.display_label)else"NBA_SPREAD_MONO","event_id":spec.event_id,"title":spec.title,"box_cost_net":g,"box_cost_gross":b,"middle_width_pts":j,"leg_a":c,"leg_b":d,"close_ts":spec.settle_est_ts,"label":f"{c.display_label} + {d.display_label}"})
 k=[lg for lg in spec.total_legs if lg.relation=="OVER"and lg.token_id in best_asks_by_token];l=[lg for lg in spec.total_legs if lg.relation=="UNDER"and lg.token_id in best_asks_by_token]
 for e in k:
  o=float(best_asks_by_token[e.token_id])
  if not(.01<=o<=.99):continue
  r=_net_unit_ask(o,e.fee_rate,e.fee_exponent)
  for f in l:
   if e.market_id==f.market_id or e.threshold>=f.threshold-1e-6:continue
   p=float(best_asks_by_token[f.token_id])
   if not(.01<=p<=.99):continue
   b=round(o+p,4);g=round(r+_net_unit_ask(p,f.fee_rate,f.fee_exponent),4)
   if g<=max_box_cost_net:a.append({"box_kind":"NBA_TOTAL_MONO","event_id":spec.event_id,"title":spec.title,"box_cost_net":g,"box_cost_gross":b,"middle_width_pts":round(f.threshold-e.threshold,1),"leg_a":e,"leg_b":f,"close_ts":spec.settle_est_ts,"label":f"{e.display_label} + {f.display_label}"})
 a.sort(key=lambda x:(float(x["box_cost_net"]),-float(x["middle_width_pts"])));return a
def parse_zero_fee_negrisk_slate(ev,series_slug,allow_mixed_fees=True):
 if not ev.get("negRisk")or ev.get("closed")or ev.get("archived"):return None
 d=ev.get("markets")or[]
 if len(d)<3:return None
 b=_parse_iso_ts(ev.get("endDate"))
 if not b:return None
 a=[]
 for m in d:
  if m.get("archived"):continue
  if m.get("closed"):
   e=m.get("outcomePrices")
   if Z0(e,str):
    try:e=json.loads(e)
    except Z5:e=None
   if not(Z0(e,list)and len(e)>=2 and float(e[1])>=.99):return None
   continue
  g,f=_extract_market_fee_rate(m)
  if g>.0 and not allow_mixed_fees:return None
  c=_parse_clob_tokens(m)
  if not c:return None
  a.append({"market_id":str(m.get("id")or""),"condition_id":str(m.get("conditionId")or""),"label":str(m.get("groupItemTitle")or m.get("question")or""),"yes_token":c[0],"no_token":c[1],"fee_rate":g,"fee_exponent":f,"rewards_min_size":float(m.get("rewardsMinSize")or.0),"rewards_max_spread":float(m.get("rewardsMaxSpread")or.0)})
 if len(a)<3:return None
 return ZeroFeeNegRiskSlateSpec(event_id=str(ev.get("id")or""),series_slug=series_slug,title=str(ev.get("title")or series_slug),end_ts=float(b),brackets=a,neg_risk_augmented=bool(ev.get("negRiskAugmented",False)))
@dataclass
class MultiSportCorridorLeg:market_id:str;condition_id:str;scope_key:str;token_id:str;opp_token_id:str;side_index:int;side_label:str;display_label:str;relation:str;threshold:float;fee_rate:float=.0;fee_exponent:float=1.;neg_risk:bool=False
@dataclass
class MultiSportCorridorSpec:
 event_id:str;slug:str;sport:str;title:str;team_a:str;team_b:str;start_ts:float;settle_est_ts:float;legs_by_scope:Dict[str,List[MultiSportCorridorLeg]]=field(default_factory=dict)
 @property
 def legs(self):return[lg for sc_lgs in self.legs_by_scope.values()for lg in sc_lgs]
_SPREAD_PERIOD_MAP={"spreads":"FG","first_half_spreads":"1H","second_half_spreads":"2H","q1_spreads":"Q1","q2_spreads":"Q2","q3_spreads":"Q3","q4_spreads":"Q4"};_TOTAL_PERIOD_MAP={"totals":"FG","first_half_totals":"1H","second_half_totals":"2H","q1_totals":"Q1","q2_totals":"Q2","q3_totals":"Q3","q4_totals":"Q4"};_TEAM_TOTAL_PERIOD_MAP={"team_totals":"FG_TEAM","first_half_team_totals":"1H_TEAM","second_half_team_totals":"2H_TEAM"}
def _infer_sport_tag(ev,sport_hint=""):
 if sport_hint:return sport_hint.upper()
 d=str(ev.get("slug")or"").lower()
 for e,b in(("nba-","NBA"),("nfl-","NFL"),("cfb-","CFB"),("nhl-","NHL"),("mlb-","MLB"),("atp-","TENNIS"),("wta-","TENNIS"),("lol-","ESPORTS"),("cs2-","ESPORTS")):
  if d.startswith(e):return b
 for a in(ev.get("series")or[]):
  if Z0(a,dict):
   c=str(a.get("slug")or"").lower()
   for f,b in(("nba","NBA"),("nfl","NFL"),("cfb","CFB"),("nhl","NHL")):
    if f in c:return b
 return"SPORTS"
def parse_multi_sport_corridor_event(ev,sport_hint="",now_ts=None,skip_nba_fg_zero_fee=True):
 P=float(now_ts if now_ts is not None else time.time())
 if ev.get("closed")or ev.get("archived")or ev.get("negRisk"):return None
 G=ev.get("markets")or[]
 if len(G)<4:return None
 I=_infer_sport_tag(ev,sport_hint);h,i="","";b=None
 for H in("moneyline","spreads","first_half_spreads"):
  for m in G:
   if m.get("closed")or str(m.get("sportsMarketType")or"").strip().lower()!=H:continue
   d=m.get("outcomes")
   if Z0(d,str):
    try:d=json.loads(d)
    except Z5:d=None
   if Z0(d,list)and len(d)==2:
    R,S=str(d[0]).strip(),str(d[1]).strip()
    if{_norm_team(R),_norm_team(S)}not in({"yes","no"},{"over","under"})and _norm_team(R)!=_norm_team(S):h,i=R,S;b=_parse_iso_ts(m.get("gameStartTime")or ev.get("startDate")or ev.get("endDate"));break
  if h and i:break
 o,r=_norm_team(h),_norm_team(i)
 if b is None:
  for m in G:
   b=_parse_iso_ts(m.get("gameStartTime"))
   if b:break
 if b is None:b=_parse_iso_ts(ev.get("endDate"))or(P+7200.)
 if P>b+6.5*3600.:return None
 w=max(b+3.75*3600.,P+1800.);a={}
 for m in G:
  if m.get("closed")or m.get("archived")or m.get("negRisk"):continue
  A=str(m.get("sportsMarketType")or"").strip().lower()
  if A not in _SPREAD_PERIOD_MAP and A not in _TOTAL_PERIOD_MAP and A not in _TEAM_TOTAL_PERIOD_MAP:continue
  M,v=_extract_market_fee_rate(m)
  if skip_nba_fg_zero_fee and I=="NBA"and M==.0 and A in("spreads","totals"):continue
  q=_parse_clob_tokens(m)
  if not q:continue
  d=m.get("outcomes")
  if Z0(d,str):
   try:d=json.loads(d)
   except Z5:d=None
  if not Z0(d,list)or len(d)<2:continue
  t=str(m.get("question")or"");D=str(m.get("id")or"");C=str(m.get("conditionId")or"")
  if A in _SPREAD_PERIOD_MAP:
   if not o or not r:continue
   u=_SPREAD_PERIOD_MAP[A]
   if u=="FG"and any(bad in t.lower()for bad in("1h ","2h ","1q ","2q ","3q ","4q ","half","quarter")):continue
   J=_SPREAD_FAV_RE.search(t)
   if not J:continue
   p=_norm_team(J.group(1));f=float(J.group(2))
   if not _is_half_integer(f):continue
   N,Q=_norm_team(d[0]),_norm_team(d[1])
   if{N,Q}!={o,r}or p not in(o,r):continue
   g=0 if N==p else 1;k=1-g;l,n=q[g],q[k];x="YES"if g==0 else"NO";y="YES"if k==0 else"NO";z=""if u=="FG"else f"{u} ";e=f"{u}:SPREAD"
   if p==o:K=round(-f,2);a.setdefault(e,[]).extend([MultiSportCorridorLeg(D,C,e,l,n,g,x,f"{z}{h} {f:+g}","GT",K,M,v,False),MultiSportCorridorLeg(D,C,e,n,l,k,y,f"{z}{i} {-f:+g}","LT",K,M,v,False)])
   else:K=round(f,2);a.setdefault(e,[]).extend([MultiSportCorridorLeg(D,C,e,l,n,g,x,f"{z}{i} {f:+g}","LT",K,M,v,False),MultiSportCorridorLeg(D,C,e,n,l,k,y,f"{z}{h} {-f:+g}","GT",K,M,v,False)])
  elif A in _TOTAL_PERIOD_MAP:
   u=_TOTAL_PERIOD_MAP[A]
   if u=="FG"and any(bad in t.lower()for bad in("1h ","2h ","1q ","2q ","3q ","4q ","half","quarter","team total")):continue
   j=m.get("line")
   if j is None:continue
   c=float(j)
   if c<=.0 or not _is_half_integer(c):continue
   if _norm_team(d[0])!="over"or _norm_team(d[1])!="under":continue
   z=""if u=="FG"else f"{u} ";e=f"{u}:TOTAL";a.setdefault(e,[]).extend([MultiSportCorridorLeg(D,C,e,q[0],q[1],0,"YES",f"{z}Over {c:g}","OVER",c,M,v,False),MultiSportCorridorLeg(D,C,e,q[1],q[0],1,"NO",f"{z}Under {c:g}","UNDER",c,M,v,False)])
  elif A in _TEAM_TOTAL_PERIOD_MAP:
   if not o or not r:continue
   j=m.get("line")
   if j is None:continue
   c=float(j)
   if c<=.0 or not _is_half_integer(c):continue
   if _norm_team(d[0])!="over"or _norm_team(d[1])!="under":continue
   F=t.split("O/U")[0].lower()if"O/U"in t else t.lower();E=o in F;O=r in F
   if E==O:continue
   L=o if E else r;B=h if E else i;u=_TEAM_TOTAL_PERIOD_MAP[A];z=""if u=="FG_TEAM"else f"{u.split('_')[0]} ";e=f"{u}:{L}";a.setdefault(e,[]).extend([MultiSportCorridorLeg(D,C,e,q[0],q[1],0,"YES",f"{z}{B} Over {c:g}","OVER",c,M,v,False),MultiSportCorridorLeg(D,C,e,q[1],q[0],1,"NO",f"{z}{B} Under {c:g}","UNDER",c,M,v,False)])
 s={sc:lgs for sc,lgs in a.items()if len({T.market_id for T in lgs})>=2}
 if not s:return None
 return MultiSportCorridorSpec(event_id=str(ev.get("id")or""),slug=str(ev.get("slug")or""),sport=I,title=str(ev.get("title")or f"{h} vs. {i}"),team_a=h,team_b=i,start_ts=float(b),settle_est_ts=float(w),legs_by_scope=s)
def detect_multi_sport_corridor_boxes(spec,best_asks_by_token,max_box_cost_net=1.08):
 a=[]
 for j,m in spec.legs_by_scope.items():
  if j.endswith(":SPREAD"):g,e,f="GT","LT","SPREAD_CORRIDOR"
  else:g,e,f="OVER","UNDER","TOTAL_CORRIDOR"
  i=[lg for lg in m if lg.relation==g and lg.token_id in best_asks_by_token];h=[lg for lg in m if lg.relation==e and lg.token_id in best_asks_by_token]
  for b in i:
   k=float(best_asks_by_token[b.token_id])
   if not(.01<=k<=.99):continue
   n=_net_unit_ask(k,b.fee_rate,b.fee_exponent)
   for c in h:
    if b.market_id==c.market_id or b.threshold>=c.threshold-1e-6:continue
    l=float(best_asks_by_token[c.token_id])
    if not(.01<=l<=.99):continue
    o=_net_unit_ask(l,c.fee_rate,c.fee_exponent);d=round(n+o,4)
    if d<=max_box_cost_net:a.append({"box_kind":f"{spec.sport}_{f}","sport":spec.sport,"scope":j,"event_id":spec.event_id,"title":spec.title,"box_cost_net":d,"box_cost_gross":round(k+l,4),"middle_width_pts":round(c.threshold-b.threshold,1),"leg_a":b,"leg_b":c,"close_ts":spec.settle_est_ts,"label":f"{b.display_label} + {c.display_label}"})
 a.sort(key=lambda x:(float(x["box_cost_net"]),-float(x["middle_width_pts"])));return a
@dataclass
class NegRiskConvertSlateSpec:event_id:str;slug:str;title:str;neg_risk_market_id:str;neg_risk_augmented:bool;total_market_count:int;is_closed_convert_safe:bool;end_ts:float;brackets:List[Dict[str,Any]]
def parse_negrisk_convert_event(ev):
 if ev.get("closed")or ev.get("archived"):return None
 if not(ev.get("enableNegRisk")or ev.get("negRisk")):return None
 q=ev.get("markets")or[]
 if len(q)<2:return None
 n=_parse_iso_ts(ev.get("endDate"))
 if not n:return None
 f=str(ev.get("negRiskMarketID")or"").strip().lower();o=bool(ev.get("negRiskAugmented",True));g=len(f)==66 and f.startswith("0x");a=[];c=True;d=False;s=re.compile(r"(?:\bplaceholder\b|^(?:person|party|option|candidate|team|player)\s+[a-z0-9]{1,2}$)",re.IGNORECASE)
 for m in q:
  j=str(m.get("groupItemTitle")or m.get("question")or"").strip()
  if s.search(j):d=True
  if m.get("archived")or m.get("closed")or m.get("active")is False:c=False;continue
  r=_parse_clob_tokens(m)
  if not r:c=False;continue
  v,u=_extract_market_fee_rate(m);k=str(m.get("questionID")or"").strip().lower();l=None
  if g and len(k)==66 and k.startswith("0x")and k[:64]==f[:64]:
   try:l=int(k[64:],16)
   except ValueError:l=None
  a.append({"market_id":str(m.get("id")or""),"condition_id":str(m.get("conditionId")or""),"question_id":k,"question_index":l,"label":j[:48],"yes_token":r[0],"no_token":r[1],"fee_rate":v,"fee_exponent":u})
 if len(a)<2:return None
 i=len(q);p={b["question_index"]for b in a if Z0(b.get("question_index"),int)};t=f"{ev.get('title')or''} {ev.get('slug')or''}";e=is_conditional_negrisk_missing_catchall(t,[str(b.get("label")or"")for b in a]);h=bool((not o)and(not d)and(not e)and g and c and 3<=i<=40 and len(a)==i and p==set(range(i)))
 if h:a.sort(key=lambda b:int(b["question_index"]))
 return NegRiskConvertSlateSpec(event_id=str(ev.get("id")or""),slug=str(ev.get("slug")or""),title=str(ev.get("title")or ev.get("slug")or""),neg_risk_market_id=f,neg_risk_augmented=o,total_market_count=i,is_closed_convert_safe=h,end_ts=float(n),brackets=a)
def detect_negrisk_no_pair_boxes(spec,best_no_asks,max_box_cost_net=1.04):
 d=[]
 for b in spec.brackets:
  o=b["no_token"]
  if o not in best_no_asks:continue
  n=float(best_no_asks[o])
  if.01<=n<=.985:d.append((b,n,_net_unit_ask(n,float(b["fee_rate"]),float(b["fee_exponent"]))))
 d.sort(key=lambda x:x[2]);a=d[:12];e=[]
 for i in range(len(a)):
  h,l,f=a[i]
  for j in range(i+1,len(a)):
   k,m,g=a[j]
   if h["market_id"]==k["market_id"]:continue
   c=round(f+g,4)
   if c<=max_box_cost_net:e.append({"mode":"NR_NO_PAIR_BOX","event_id":spec.event_id,"slug":spec.slug,"title":spec.title,"box_cost_net":c,"box_cost_gross":round(l+m,4),"bracket_a":h,"bracket_b":k,"close_ts":spec.end_ts,"label":f"NO[{h['label']}] + NO[{k['label']}]"})
 e.sort(key=lambda x:float(x["box_cost_net"]));return e
def _walk_side_exact_shares(levels_raw,shares_req,fee_rate,fee_exp,is_ask):
 e=sorted([(float(x["price"]),float(x["size"]))for x in(levels_raw or[])if float(x.get("price",0))>0 and float(x.get("size",0))>0],key=lambda t:(t[0]if is_ask else-t[0]))
 if not e:return None
 n=e[0][0];i=(min(.5,max(.0,(fee_rate*((n*(1.-n))**fee_exp))/n))if(is_ask and fee_rate>.0 and.0<n<1.)else.0);a=(math.ceil((float(shares_req)/(1.-i))*1e2-1e-9)/1e2)if(is_ask and i>.0)else float(shares_req);l=float(a);h=.0;d=e[0][0];k=round(e[0][0]*e[0][1],2)
 for o,p in e:
  m=min(l,p);h+=m*o;d=o;l-=m
  if l<=1e-6:break
 if l>1e-5:return None
 g=h/a
 if is_ask:f=_net_unit_ask(g,fee_rate,fee_exp);b=float(shares_req)*f;c=max(.0,b-float(shares_req)*g)
 else:j=fee_rate*((g*(1.-g))**fee_exp)if fee_rate>.0 else.0;c=float(shares_req)*j;b=max(.0,h-c);f=b/float(shares_req)
 return{"vwap":round(g,5),"gross_shares":round(a,2),"net_per_share":round(f,5),"net_cash_usd":round(b,4),"fee_usd":round(c,4),"worst_px":round(d,4),"l1_usd":k}
def detect_negrisk_convert_positions_arbs(spec,books_by_token,target_budget_usd=120.,min_net_edge_per_share=.01,min_shares=8,min_net_edge_per_set=None):
 if min_net_edge_per_set is not None:min_net_edge_per_share=float(min_net_edge_per_set)
 if not spec.is_closed_convert_safe:return[]
 E=len(spec.brackets)
 if E<3:return[]
 a=[]
 for S,b in enumerate(spec.brackets):
  O=books_by_token.get(b["yes_token"])or{};N=books_by_token.get(b["no_token"])or{};y=sorted([(float(x["price"]),float(x["size"]))for x in(N.get("asks")or[])if float(x.get("price",0))>0 and float(x.get("size",0))>0],key=lambda t:t[0]);D=sorted([(float(x["price"]),float(x["size"]))for x in(O.get("bids")or[])if float(x.get("price",0))>0 and float(x.get("size",0))>0],key=lambda t:-t[0]);T,U=float(b["fee_rate"]),float(b["fee_exponent"]);B=_net_unit_ask(y[0][0],T,U)if y else 9.9;I=y[0][1]if y else.0
  if D:M=D[0][0];o=max(.0,M-(T*((M*(1.-M))**U)if T>0 else.0));C=D[0][1]
  else:o,C=-1.,.0
  H=o+B-1.;a.append((H,S,b,B,I,o,C))
 a.sort(key=lambda t:-t[0]);h=[]
 if a[0][5]>.0:K=[a[0][1]];P=[t[1]for t in a[1:]];h.append((sorted(P),K))
 if E>=4 and a[0][5]>.0 and a[1][5]>.0:L=sorted([a[0][1],a[1][1]]);Q=[t[1]for t in a[2:]];h.append((sorted(Q),L))
 J=[];A={i:spec.brackets[i]for i in range(E)}
 for n,z in h:
  v=len(n)
  if v<2:continue
  g=sum(next(t[3]for t in a if t[1]==i)for i in n)
  if g<=.0 or g>=float(v):continue
  G=min([next(t[4]for t in a if t[1]==i)for i in n]+[next(t[6]for t in a if t[1]==k)for k in z]);u=int(math.floor(min(G,target_budget_usd/max(.25,g))))
  if u<min_shares:continue
  f=[];s=True
  for i in n:
   R=A[i];V=_walk_side_exact_shares((books_by_token.get(R["no_token"])or{}).get("asks")or[],float(u),float(R["fee_rate"]),float(R["fee_exponent"]),is_ask=True)
   if V is None:s=False;break
   f.append((R,V))
  if not s:continue
  c=[]
  for k in z:
   q=A[k];W=_walk_side_exact_shares((books_by_token.get(q["yes_token"])or{}).get("bids")or[],float(u),float(q["fee_rate"]),float(q["fee_exponent"]),is_ask=False)
   if W is None:s=False;break
   c.append((q,W))
  if not s:continue
  d=sum(w["net_per_share"]for _,w in f);e=sum(w["net_per_share"]for _,w in c);j=float(v-1);l=j+e;r=round(l-d,5)
  if r<min_net_edge_per_share:continue
  p=[int(A[i]["question_index"])for i in n];m=sum(1<<X for X in p);F=min([w["l1_usd"]for _,w in f]+[w["l1_usd"]for _,w in c]);J.append({"mode":"NR_CONV_POSITIONS_INSTANT","event_id":spec.event_id,"slug":spec.slug,"title":spec.title,"neg_risk_market_id":spec.neg_risk_market_id,"m_no_legs":v,"n_total":E,"question_indices":p,"no_question_indices":p,"index_set":m,"index_set_int":m,"shares":u,"no_cost_per_share":round(d,4),"no_cost_net_per_set":round(d,4),"usdc_converted_per_share":j,"usdc_released_per_set":j,"yes_bid_proceeds_per_share":round(e,4),"yes_bid_proceeds_net_per_set":round(e,4),"net_proceeds_per_share":round(l,4),"net_edge_per_share":round(r,4),"net_edge_per_set":round(r,4),"total_cost_usd":round(sum(w["net_cash_usd"]for _,w in f),2),"total_net_profit_usd":round(u*r,2),"total_fee_usd":round(sum(w["fee_usd"]for _,w in f)+sum(w["fee_usd"]for _,w in c),4),"l1_usd":round(F,2),"no_legs":[{"token_id":b["no_token"],"bracket":b,"walk":w}for b,w in f],"yes_sell_legs":[{"token_id":b["yes_token"],"bracket":b,"walk":w}for b,w in c],"close_ts":spec.end_ts,"label":f"CONV({v}xNO->${v-1}+SELL[{','.join(b['label'][:14]for b,_ in c)}])"})
 J.sort(key=lambda x:-float(x["net_edge_per_share"]));return J
def compare_polymarket_and_decimal_sportsbook_box(*,pm_yes_ask,pm_no_ask,ext_back_yes_decimal,ext_back_no_decimal,ext_commission_rate=.0,pm_fee_rate=.0,pm_fee_exponent=1.,use_pm_maker=False,rules_parity_verified=True):
 c=min(.25,max(.0,float(ext_commission_rate)));j=float(pm_yes_ask)if use_pm_maker else _net_unit_ask(float(pm_yes_ask),float(pm_fee_rate),float(pm_fee_exponent));i=float(pm_no_ask)if use_pm_maker else _net_unit_ask(float(pm_no_ask),float(pm_fee_rate),float(pm_fee_exponent));h=1./(1.+(float(ext_back_yes_decimal)-1.)*(1.-c));g=1./(1.+(float(ext_back_no_decimal)-1.)*(1.-c));b=round(j+g,6);a=round(i+h,6)
 if b<=a:f="BUY_PM_YES__BACK_EXT_NO";e=b
 else:f="BUY_PM_NO__BACK_EXT_YES";e=a
 d=round(1.-e,6);return{"best_direction":f,"all_in_unit_cost":e,"net_edge_per_dollar_payout":d,"net_edge_bps":round(d*1e4,2),"rules_parity_verified":bool(rules_parity_verified),"actionable":bool(rules_parity_verified and d>.0)}
# ======================================================================================
# [11/16] MODULE: src/polymarket_research/macro_counting_ctf_engine.py
# PURPOSE: Phase-2 Multi-Vertical Structural & Oracle Engine (TW1 xtracker, FED1 125-State LP, COND1 Oil-Senate, CTF Overround, AAA Gas, D2 12PM)
# ======================================================================================

Z0=isinstance;Z5=Exception
import json;import logging;import math;import re;import threading;import time;import unicodedata;import urllib.request;from dataclasses import dataclass,field;from datetime import date,datetime,timedelta,timezone;from typing import Any,Dict,List,Optional,Tuple;from zoneinfo import ZoneInfo;_MACRO_FEED_LOCK=threading.RLock();_MACRO_FEED_CLIENT=None;_MACRO_FEED_CACHE=(.0,"",{})
def _get_macro_event_feed_client():
 global _MACRO_FEED_CLIENT
 with _MACRO_FEED_LOCK:
  if _MACRO_FEED_CLIENT is None:
   try:from src.polymarket_research.riskless_fast_feeds import MacroEventFeedClient as a;_MACRO_FEED_CLIENT=a()
   except Z5:_MACRO_FEED_CLIENT=False
  return None if _MACRO_FEED_CLIENT is False else _MACRO_FEED_CLIENT
from src.polymarket_research.barrier_onetouch_svi_engine import first_passage_touch_prob;from src.polymarket_research.tradfi_sports_zero_fee_engine import(_extract_market_fee_rate,_net_unit_ask,_parse_clob_tokens,_parse_iso_ts);logger=logging.getLogger("MacroCountingCTF")
try:from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz;NY_TZ=get_us_eastern_tz()
except Z5:
 try:NY_TZ=ZoneInfo("America/New_York")
 except Z5:NY_TZ=timezone(timedelta(hours=-4))
CHROME_UA=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36");XTRACKER_ALL_HANDLES=("elonmusk","cz_binance","WhiteHouse","ZelenskyyUa","tedcruz","realDonaldTrump");COUNTING_SERIES_HANDLES=(("elon-tweets","elonmusk"),("elon-tweets-48h","elonmusk"),("cz-tweets","cz_binance"),("cz-binance-tweets","cz_binance"),("whitehouse-tweets","WhiteHouse"),("white-house-tweets","WhiteHouse"),("zelenskyy-tweets","ZelenskyyUa"),("ted-cruz-tweets","tedcruz"),("tedcruz-tweets","tedcruz"),("trump-truth-social","realDonaldTrump"));FOMC_PARLAY_SERIES=("fomc","fed-3-parlay");OIL_SENATE_SLUGS=("which-party-will-win-the-senate-in-2026","who-wins-the-senate-pending-oil-below-85-before-the-midterms","who-wins-the-senate-pending-oil-above-or-below-80-before-the-midterms");GAS_SERIES_SLUGS=("us-gas-price-daily","gas-price-hits-weekly");GAS_R0_SERIES_SLUGS=("us-gas-price-daily","gas-price-hits-weekly","gas-price-hits-monthly","what-will-gas-hit-by-end-of-nov");AI_SERIES_SLUGS=("best-ai-company","chinese-ai-1");HOURLY_BINANCE_SERIES={"BTC":"btc-up-or-down-hourly","ETH":"eth-up-or-down-hourly","SOL":"solana-up-or-down-hourly","XRP":"xrp-up-or-down-hourly","BNB":"bnb-up-or-down-hourly","DOGE":"doge-up-or-down-hourly"};_XTRACKER_CACHE={};_AAA_GAS_CACHE=(.0,None)
@dataclass
class CountingBracket:market_id:str;condition_id:str;label:str;low_count:int;high_count:float;yes_token:str;no_token:str;fee_rate:float=.0;rewards_min_size:float=.0;rewards_max_spread:float=.0;neg_risk:bool=True;fee_exponent:float=1.
@dataclass
class CountingSlateSpec:event_id:str;slug:str;series_slug:str;handle:str;title:str;window_start_ts:float;window_end_ts:float;gamma_closed_floor:int;brackets:List[CountingBracket]=field(default_factory=list)
_CNT_LT_RE=re.compile(r"^\s*(?:<|under\s+|less than\s+)(\d+)\s*$",re.IGNORECASE);_CNT_PLUS_RE=re.compile(r"^\s*(\d+)\s*\+\s*$|^\s*(\d+)\s+or\s+more\s*$",re.IGNORECASE);_CNT_RNG_RE=re.compile(r"^\s*(\d+)\s*[-–—to]+\s*(\d+)\s*$",re.IGNORECASE);_DESC_WINDOW_RE=re.compile(r"(?:from|between)\s+([A-Za-z]+\s+\d{1,2})(?:,\s*(\d{4}))?,?\s+(\d{1,2}:\d{2}\s*[AP]M)\s*ET\s+" r"(?:to|and)\s+([A-Za-z]+\s+\d{1,2}),?\s*(\d{4}),?\s+(\d{1,2}:\d{2}\s*[AP]M)\s*ET",re.IGNORECASE)
def parse_count_bracket_bounds(label):
 s=str(label or"").strip().replace(",","");c=_CNT_LT_RE.match(s)
 if c:v=int(c.group(1));return(0,float(v-1))if v>0 else None
 a=_CNT_PLUS_RE.match(s)
 if a:v=int(a.group(1)or a.group(2));return(v,float("inf"))
 b=_CNT_RNG_RE.match(s)
 if b:
  e,d=int(b.group(1)),int(b.group(2))
  if d>=e>=0:return(e,float(d))
 return None
def _parse_et_window_from_description(desc,fallback_end_ts):
 m=_DESC_WINDOW_RE.search(str(desc or""))
 if m:
  b,a,c,d,f,e=m.groups();h=int(f);j=int(a)if a else h
  try:
   g=datetime.strptime(f"{b} {j} {c.upper().replace(' ','')}","%B %d %Y %I:%M%p");i=datetime.strptime(f"{d} {h} {e.upper().replace(' ','')}","%B %d %Y %I:%M%p")
   if g>i and not a:g=g.replace(year=h-1)
   k=g.replace(tzinfo=NY_TZ).timestamp();l=i.replace(tzinfo=NY_TZ).timestamp()
   if l>k:return k,l
  except Z5:pass
 return fallback_end_ts-7.*86400.,fallback_end_ts
def parse_counting_slate_event(ev,series_slug,handle):
 if ev.get("closed")or ev.get("archived"):return None
 d=_parse_iso_ts(ev.get("endDate"))
 if not d:return None
 e=ev.get("markets")or[]
 if len(e)<3:return None
 l=str(ev.get("description")or(e[0].get("description")if e else"")or"");f,k=_parse_et_window_from_description(l,float(d));a=0;c=[]
 for m in e:
  if m.get("archived"):continue
  o=str(m.get("groupItemTitle")or m.get("question")or"");j=parse_count_bracket_bounds(o)
  if j is None:continue
  n,g=j
  if m.get("closed"):
   i=m.get("outcomePrices")
   if Z0(i,str):
    try:i=json.loads(i)
    except Z5:i=None
   if Z0(i,list)and len(i)>=2 and float(i[1])>=.99 and math.isfinite(g):a=max(a,int(g)+1)
   elif Z0(i,list)and len(i)>=2 and float(i[0])>=.99:return None
   continue
  q,p=_extract_market_fee_rate(m);h=_parse_clob_tokens(m)
  if not h:continue
  c.append(CountingBracket(market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),label=o,low_count=n,high_count=g,yes_token=h[0],no_token=h[1],fee_rate=q,rewards_min_size=float(m.get("rewardsMinSize")or.0),rewards_max_spread=float(m.get("rewardsMaxSpread")or.0),neg_risk=bool(m.get("negRisk")if m.get("negRisk")is not None else ev.get("negRisk",True)),fee_exponent=p))
 if len(c)<2:return None
 c.sort(key=lambda b:b.low_count);return CountingSlateSpec(event_id=str(ev.get("id")or""),slug=str(ev.get("slug")or""),series_slug=series_slug,handle=handle,title=str(ev.get("title")or series_slug),window_start_ts=f,window_end_ts=k,gamma_closed_floor=a,brackets=c)
def fetch_xtracker_user_stats_sync(handle,ttl_sec=60.):
 m=time.time();a=_XTRACKER_CACHE.get(handle)
 if a and(m-a[0])<ttl_sec:return a[1]
 k={}
 try:
  o=urllib.request.Request(f"https://xtracker.polymarket.com/api/users/{handle}",headers={"User-Agent":CHROME_UA})
  with urllib.request.urlopen(o,timeout=5.)as r:h=json.loads(r.read().decode("utf-8",errors="replace")).get("data")or{}
  for q in(h.get("trackings")or[]):
   if not q.get("isActive"):continue
   l=str(q.get("id")or"");f=str(q.get("marketLink")or"");e=f.rstrip("/").split("/")[-1]if f else""
   if not l or not e:continue
   j=urllib.request.Request(f"https://xtracker.polymarket.com/api/trackings/{l}?includeStats=true",headers={"User-Agent":CHROME_UA})
   with urllib.request.urlopen(j,timeout=5.)as s:p=json.loads(s.read().decode("utf-8",errors="replace")).get("data")or{}
   g=p.get("stats")or{};c=[];b=False
   for n in(g.get("daily")or[]):
    d=str(n.get("date")or"").strip()
    if len(d)==10:b=True
    i=_parse_iso_ts(d)
    if i is not None:c.append((float(i),int(n.get("count")or 0)))
   k[e]={"tracking_id":l,"total":int(g.get("total")or 0),"start_ts":_parse_iso_ts(p.get("startDate"))or.0,"end_ts":_parse_iso_ts(p.get("endDate"))or.0,"hourly":c,"daily_tz_pad":1.8e4 if b else.0}
  _XTRACKER_CACHE[handle]=(m,k)
 except Z5:
  if a:return a[1]
 return k
def evaluate_counting_dead_no_locks(slate,xtracker_by_slug,safety_post_buffer=2):
 e=xtracker_by_slug.get(slate.slug)or{};b=int(e.get("total")or 0);a=max(int(slate.gamma_closed_floor),b);c=[]
 for d in slate.brackets:
  if math.isfinite(d.high_count)and a>=int(d.high_count)+max(1,safety_post_buffer):c.append(d)
 return a,c
def extract_xtracker_active_event_slugs(xtracker_by_handle):
 e=set();c=[]
 for d,b in(xtracker_by_handle or{}).items():
  for f in(b or{}).keys():
   a=str(f or"").strip()
   if a and a not in e:e.add(a);c.append((a,str(d)))
 return c
def detect_counting_pruned_exhaustive_yes_slate(slate,xtracker_by_slug,books_by_token,*,safety_post_buffer=2,max_bundle_cost_net=.99,max_surviving_legs=12,min_shares=5.):
 f,h=evaluate_counting_dead_no_locks(slate,xtracker_by_slug,safety_post_buffer=safety_post_buffer);n={b.market_id for b in h};c=[b for b in sorted(slate.brackets,key=lambda r:r.low_count)if b.market_id not in n]
 if not(2<=len(c)<=int(max_surviving_legs)):return None
 if not math.isinf(c[-1].high_count):return None
 if c[0].low_count>f:return None
 for w in range(len(c)-1):
  l=c[w].high_count;u=c[w+1].low_count
  if not math.isfinite(l)or int(round(l))+1!=int(u):return None
 i=max(5.,float(min_shares));g=[];d=.0;e=float("inf")
 for v in c:
  A=books_by_token.get(v.yes_token)or{};m=sorted([(float(a["price"]),float(a["size"]))for a in(A.get("asks")or[])if Z0(a,dict)and float(a.get("price",.0))>0 and float(a.get("size",.0))>0],key=lambda t:t[0])
  if not m:return None
  j,o,q=.0,.0,m[0][0]
  for z,B in m:
   p=min(B,max(.0,i-j))
   if p<=0:break
   o+=p*z;q=z;j+=p
   if j>=i-1e-6:break
  if j<i-1e-6:return None
  y=float(v.fee_rate or.0);x=float(v.fee_exponent or 1.);k=_net_unit_ask(q,y,x);d+=k;e=min(e,sum(s for _,s in m[:3]));g.append({"market_id":v.market_id,"condition_id":v.condition_id,"token_id":v.yes_token,"opp_token_id":v.no_token,"label":v.label,"side":"YES","limit_price":round(q,4),"eff_cost_ps":round(k,6),"fee_rate":y,"fee_exponent":x,"neg_risk":v.neg_risk})
 if d>float(max_bundle_cost_net)+1e-9:return None
 return{"mode":"NR0_PRUNED_EXHAUSTIVE_YES_COMPLETE_SET","event_id":slate.event_id,"slug":slate.slug,"handle":slate.handle,"verified_floor":f,"pruned_dead_count":len(h),"surviving_leg_count":len(g),"includes_unbounded_top_cap":True,"bundle_cost_net_ps":round(d,6),"net_edge_per_share":round(1.-d,6),"shares":max(5,int(math.floor(min(25.,e/1.15)))),"close_ts":slate.window_end_ts,"legs":g}
def detect_counting_subwindow_boxes(slates,best_asks_by_token,xtracker_by_handle,max_box_cost_net=1.05):
 n=[]
 for i,a in enumerate(slates):
  for j,c in enumerate(slates):
   if i==j or a.handle!=c.handle or a.event_id==c.event_id:continue
   if not(c.window_start_ts<=a.window_start_ts and a.window_end_ts<=c.window_end_ts and(c.window_end_ts-c.window_start_ts)>(a.window_end_ts-a.window_start_ts)+3600.):continue
   m=(xtracker_by_handle.get(c.handle)or{}).get(c.slug)or{};d=0
   if m.get("hourly")and a.window_start_ts>c.window_start_ts+1800.:p=float(m.get("daily_tz_pad")or.0);d=sum(u for v,u in m["hourly"]if(v-p)>=c.window_start_ts and(v+86400.+p)<=a.window_start_ts)
   t=[b for b in a.brackets if not math.isfinite(b.high_count)];r=[b for b in c.brackets if not math.isfinite(b.high_count)]
   for h in t:
    l=best_asks_by_token.get(h.no_token)
    if l is None:continue
    for g in r:
     if g.low_count<=d+h.low_count:
      e=best_asks_by_token.get(g.yes_token)
      if e is None:continue
      o=round(_net_unit_ask(float(l),h.fee_rate,h.fee_exponent)+_net_unit_ask(float(e),g.fee_rate,g.fee_exponent),4)
      if o<=max_box_cost_net:n.append({"box_kind":"TW1_UPPER_SUBWINDOW","handle":a.handle,"banked":d,"box_cost_gross":round(float(l)+float(e),4),"box_cost_net":o,"leg_a":{"token_id":h.no_token,"opp_token_id":h.yes_token,"condition_id":h.condition_id,"side":"NO","label":f"NO_48H[{h.label}]","market_id":h.market_id,"fee_rate":h.fee_rate,"fee_exponent":h.fee_exponent,"strike":float(h.low_count),"neg_risk":h.neg_risk},"leg_b":{"token_id":g.yes_token,"opp_token_id":g.no_token,"condition_id":g.condition_id,"side":"YES","label":f"YES_7D[{g.label}]","market_id":g.market_id,"fee_rate":g.fee_rate,"fee_exponent":g.fee_exponent,"strike":float(g.low_count),"neg_risk":g.neg_risk},"close_ts":max(a.window_end_ts,c.window_end_ts),"label":f"{a.handle} NO({h.label} short) + YES({g.label} long, banked={d})"})
   s=[b for b in a.brackets if b.low_count==0 and math.isfinite(b.high_count)];q=[b for b in c.brackets if b.low_count==0 and math.isfinite(b.high_count)]
   for g in q:
    k=best_asks_by_token.get(g.no_token)
    if k is None:continue
    for h in s:
     if int(g.high_count)<=d+int(h.high_count):
      f=best_asks_by_token.get(h.yes_token)
      if f is None:continue
      o=round(_net_unit_ask(float(k),g.fee_rate,g.fee_exponent)+_net_unit_ask(float(f),h.fee_rate,h.fee_exponent),4)
      if o<=max_box_cost_net:n.append({"box_kind":"TW1_LOWER_SUBWINDOW","handle":a.handle,"banked":d,"box_cost_gross":round(float(k)+float(f),4),"box_cost_net":o,"leg_a":{"token_id":g.no_token,"opp_token_id":g.yes_token,"condition_id":g.condition_id,"side":"NO","label":f"NO_7D[{g.label}]","market_id":g.market_id,"fee_rate":g.fee_rate,"fee_exponent":g.fee_exponent,"strike":float(g.high_count),"neg_risk":g.neg_risk},"leg_b":{"token_id":h.yes_token,"opp_token_id":h.no_token,"condition_id":h.condition_id,"side":"YES","label":f"YES_48H[{h.label}]","market_id":h.market_id,"fee_rate":h.fee_rate,"fee_exponent":h.fee_exponent,"strike":float(h.high_count),"neg_risk":h.neg_risk},"close_ts":max(a.window_end_ts,c.window_end_ts),"label":f"{a.handle} NO({g.label} long) + YES({h.label} short, banked={d})"})
 n.sort(key=lambda x:float(x["box_cost_net"]));return n
FOMC_ACTIONS=("CUT50","CUT25","PAUSE","HIKE25","HIKE50");FOMC_STATES_3M=[(a,b,c)for a in FOMC_ACTIONS for b in FOMC_ACTIONS for c in FOMC_ACTIONS];ALL_FOMC_MASK=(1<<len(FOMC_STATES_3M))-1
def _classify_single_fomc_label(label):
 s=str(label or"").strip().lower()
 if"no change"in s or s=="pause":return"PAUSE"
 c=bool(re.search(r"\b50\s*\+?|\b50\s*bps",s));a="25+"in s;b=bool(re.search(r"(?<![.\d])25(?![.\d])",s))
 if c and("decrease"in s or"cut"in s):return"CUT50"
 if a and("decrease"in s or"cut"in s):return"CUT25+"
 if a and("increase"in s or"hike"in s):return"HIKE25+"
 if b and("decrease"in s or"cut"in s):return"CUT25"
 if b and("increase"in s or"hike"in s):return"HIKE25"
 if c and("increase"in s or"hike"in s):return"HIKE50"
 return None
_FOMC_LABEL_ACTION_SET={"CUT25+":("CUT25","CUT50"),"HIKE25+":("HIKE25","HIKE50")}
def _parlay_word_matches(word,action):
 w=word.strip().lower()
 if w=="pause":return action=="PAUSE"
 if w=="cut":return action in("CUT25","CUT50")
 if w=="hike":return action in("HIKE25","HIKE50")
 return False
def build_fomc_truth_table_legs(fomc_events,parlay_events,sep_2026_realized_action=None):
 l=[]
 for s in fomc_events:
  if s.get("closed"):continue
  n=str(s.get("slug")or"").lower();b=_parse_iso_ts(s.get("endDate"))or.0;r=0 if"october"in n else(1 if"december"in n else(2 if"january"in n else-1))
  if r<0 or b<=0:continue
  o=("OCT","DEC","JAN")[r]
  for m in(s.get("markets")or[]):
   if m.get("closed"):continue
   M,L=_extract_market_fee_rate(m);e=_parse_clob_tokens(m);z=_classify_single_fomc_label(str(m.get("groupItemTitle")or m.get("question")or""))
   if not e or not z:continue
   c=0;u=_FOMC_LABEL_ACTION_SET.get(z,(z,))
   for K,O in enumerate(FOMC_STATES_3M):
    if O[r]in u:c|=(1<<K)
   B=str(m.get("id")or"");A=str(m.get("conditionId")or"");G=m.get("negRisk")if Z0(m.get("negRisk"),bool)else(s.get("negRisk")if Z0(s.get("negRisk"),bool)else None);l.append({"event_group":f"FOMC_{o}","market_id":B,"condition_id":A,"token_id":e[0],"opp_token_id":e[1],"side":"YES","label":f"YES({o}:{z})","mask":c,"end_ts":b,"fee_rate":M,"fee_exponent":L,"neg_risk":G});l.append({"event_group":f"FOMC_{o}","market_id":B,"condition_id":A,"token_id":e[1],"opp_token_id":e[0],"side":"NO","label":f"NO({o}:{z})","mask":ALL_FOMC_MASK^c,"end_ts":b,"fee_rate":M,"fee_exponent":L,"neg_risk":G})
 for s in parlay_events:
  if s.get("closed"):continue
  n=str(s.get("slug")or"").lower();b=_parse_iso_ts(s.get("endDate"))or.0;f="oct-jan"in n;q="sepdec"in n and sep_2026_realized_action is not None
  if not(f or q)or b<=0:continue
  g="PARLAY_OCT_JAN"if f else"PARLAY_SEP_DEC";d=0;a=False;h=None
  for m in(s.get("markets")or[]):
   C=str(m.get("groupItemTitle")or"").strip();j=C.lower()=="other"
   if m.get("closed"):
    if not j:a=True
    continue
   M,L=_extract_market_fee_rate(m);e=_parse_clob_tokens(m)
   if not e:
    if not j:a=True
    continue
   if j:h=(m,e,M,L);continue
   i=[p.strip()for p in re.split(r"[-–—/]",C)if p.strip()]
   if len(i)!=3:a=True;continue
   c=0
   for K,(w,v,J)in enumerate(FOMC_STATES_3M):
    if f:N=_parlay_word_matches(i[0],w)and _parlay_word_matches(i[1],v)and _parlay_word_matches(i[2],J)
    else:assert sep_2026_realized_action is not None;N=_parlay_word_matches(i[0],sep_2026_realized_action)and _parlay_word_matches(i[1],w)and _parlay_word_matches(i[2],v)
    if N:c|=(1<<K)
   if c==0:a=True;continue
   d|=c;B=str(m.get("id")or"");A=str(m.get("conditionId")or"");I=m.get("negRisk")if Z0(m.get("negRisk"),bool)else(s.get("negRisk")if Z0(s.get("negRisk"),bool)else None);l.append({"event_group":g,"market_id":B,"condition_id":A,"token_id":e[0],"opp_token_id":e[1],"side":"YES","label":f"YES({g}:{C})","mask":c,"end_ts":b,"fee_rate":M,"fee_exponent":L,"neg_risk":I});l.append({"event_group":g,"market_id":B,"condition_id":A,"token_id":e[1],"opp_token_id":e[0],"side":"NO","label":f"NO({g}:{C})","mask":ALL_FOMC_MASK^c,"end_ts":b,"fee_rate":M,"fee_exponent":L,"neg_risk":I})
  if h is not None and not a:D,k,F,E=h;t=ALL_FOMC_MASK^d;y=str(D.get("id")or"");x=str(D.get("conditionId")or"");H=D.get("negRisk")if Z0(D.get("negRisk"),bool)else(s.get("negRisk")if Z0(s.get("negRisk"),bool)else None);l.append({"event_group":g,"market_id":y,"condition_id":x,"token_id":k[0],"opp_token_id":k[1],"side":"YES","label":f"YES({g}:Other)","mask":t,"end_ts":b,"fee_rate":F,"fee_exponent":E,"neg_risk":H});l.append({"event_group":g,"market_id":y,"condition_id":x,"token_id":k[1],"opp_token_id":k[0],"side":"NO","label":f"NO({g}:Other)","mask":ALL_FOMC_MASK^t,"end_ts":b,"fee_rate":F,"fee_exponent":E,"neg_risk":H})
 return l
_OIL_REGIME_RANK={"LT80":0,"B80_85":1,"GE85":2};OIL_SENATE_STATES=[(m_reg,M_reg,p)for m_reg in("LT80","B80_85","GE85")for M_reg in("LT80","B80_85","GE85")if _OIL_REGIME_RANK[m_reg]<=_OIL_REGIME_RANK[M_reg]for p in("DEM","REP","OTHER")];ALL_OIL_SENATE_MASK=(1<<len(OIL_SENATE_STATES))-1
def _infer_oil_barrier_polarity(slug_low,ev_desc,m_desc):
 c=f"{ev_desc} {m_desc}".lower();b=any(w in c for w in("hit $","hits $","reach $","reaches $","rise above","spike above","trade at or above"));a=any(w in c for w in("dip below","dips below","fall below","falls below","drop below","trade below"))
 if b and not a:return"UP_HIT"
 if a and not b:return"DOWN_DIP"
 if any(k in slug_low for k in("oil-hits-","oil-reaches-","oil-above-85","oil-above-90")):return"UP_HIT"
 return"DOWN_DIP"
def build_oil_senate_truth_table_legs(events_by_slug):
 n=[]
 for x,u in events_by_slug.items():
  if not u or u.get("closed"):continue
  e=_parse_iso_ts(u.get("endDate"))or.0
  if e<=0:continue
  g=x.lower();h=str(u.get("description")or"")
  for m in(u.get("markets")or[]):
   if m.get("closed"):continue
   C,B=_extract_market_fee_rate(m);i=_parse_clob_tokens(m)
   if not i:continue
   t=str(m.get("groupItemTitle")or m.get("question")or"").strip();k=t.lower();l=str(m.get("description")or"")
   if"pending-oil"in g and any(D in f"{h} {l}".lower()for D in("end of 2026","december 31")):continue
   b=0
   if"which-party-will-win-the-senate"in g:
    c="DEM"if"democrat"in k else("REP"if"republican"in k else None)
    if not c:continue
    for s,(_,_,o)in enumerate(OIL_SENATE_STATES):
     if o==c:b|=(1<<s)
    A="SENATE_MAIN"
   elif"pending-oil"in g:
    c="DEM"if("d senate"in k or"democrat"in k)else("REP"if("r senate"in k or"republican"in k)else None);f=85 if"85"in k else(80 if"80"in k else 0);j="<"in k or"below"in k or"less"in k;r="≥"in k or">="in k or"above"in k or"greater"in k
    if not c or f not in(80,85)or(j==r):continue
    d=_infer_oil_barrier_polarity(g,h,l)
    for s,(w,v,o)in enumerate(OIL_SENATE_STATES):
     if o!=c:continue
     a=v if d=="UP_HIT"else w;p=((a=="LT80"if j else a in("B80_85","GE85"))if f==80 else(a in("LT80","B80_85")if j else a=="GE85"))
     if p:b|=(1<<s)
    A=f"OIL_{f}_{d}_SENATE"
   else:continue
   z=str(m.get("id")or"");y=str(m.get("conditionId")or"");q=m.get("negRisk")if Z0(m.get("negRisk"),bool)else(u.get("negRisk")if Z0(u.get("negRisk"),bool)else None);n.append({"event_group":A,"market_id":z,"condition_id":y,"token_id":i[0],"opp_token_id":i[1],"side":"YES","label":f"YES[{t}]","mask":b,"end_ts":e,"fee_rate":C,"fee_exponent":B,"neg_risk":q});n.append({"event_group":A,"market_id":z,"condition_id":y,"token_id":i[1],"opp_token_id":i[0],"side":"NO","label":f"NO[{t}]","mask":ALL_OIL_SENATE_MASK^b,"end_ts":e,"fee_rate":C,"fee_exponent":B,"neg_risk":q})
 return n
def find_cross_event_bitmask_boxes(legs,best_asks_by_token,all_states_mask,max_2leg_cost=1.05,max_3leg_cost=1.03):
 b=[]
 for w in legs:
  g=best_asks_by_token.get(str(w["token_id"]));m=int(w["mask"])
  if g is not None and.002<=float(g)<=.995 and 0<m<all_states_mask:s=float(w.get("fee_rate")or.0);r=float(w.get("fee_exponent")or 1.);o=_net_unit_ask(float(g),s,r);b.append((o,float(g),m,w))
 h=[];n=len(b);a=set()
 for i in range(n):
  u,z,p,d=b[i]
  for j in range(i+1,n):
   y,A,q,e=b[j]
   if d["market_id"]==e["market_id"]or d["event_group"]==e["event_group"]:continue
   if(p|q)==all_states_mask:
    l=round(u+y,4);a.add((i,j))
    if l<=max_2leg_cost:c=bin(p&q).count("1");h.append({"n_legs":2,"box_cost_gross":round(z+A,4),"box_cost_net":l,"double_pay_states":c,"legs":[d,e],"close_ts":max(float(d["end_ts"]),float(e["end_ts"])),"label":f"{d['label']} + {e['label']}"})
 for i in range(n):
  u,z,p,d=b[i]
  if u>=max_3leg_cost:continue
  for j in range(i+1,n):
   if(i,j)in a:continue
   y,A,q,e=b[j]
   if u+y>=max_3leg_cost or d["market_id"]==e["market_id"]:continue
   t=p|q
   if t in(p,q):continue
   for k in range(j+1,n):
    if(i,k)in a or(j,k)in a:continue
    C,D,B,v=b[k];f=round(u+y+C,4)
    if f>max_3leg_cost:continue
    if v["market_id"]in(d["market_id"],e["market_id"]):continue
    if len({d["event_group"],e["event_group"],v["event_group"]})<2:continue
    if(t|B)==all_states_mask and(p|B)!=all_states_mask and(q|B)!=all_states_mask:h.append({"n_legs":3,"box_cost_gross":round(z+A+D,4),"box_cost_net":f,"double_pay_states":0,"legs":[d,e,v],"close_ts":max(float(d["end_ts"]),float(e["end_ts"]),float(v["end_ts"])),"label":f"{d['label']} + {e['label']} + {v['label']}"})
 h.sort(key=lambda x:(float(x["box_cost_net"]),int(x["n_legs"])));return h
def walk_equal_shares_overround_bids(legs_bids_spec,target_mint_budget_usd=1e2,min_net_proceeds_per_set=1.004,min_shares=8.):
 if len(legs_bids_spec)<2 or target_mint_budget_usd<=0:return{"filled":False}
 c=[];f=float("inf");a=.0
 for r in legs_bids_spec:
  n=float(r.get("fee_rate")or.0);i=float(r.get("fee_exponent")or 1.);j=sorted([(float(b["price"]),float(b["size"]))for b in(r.get("bids")or[])if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0])
  if not j:return{"filled":False}
  p,t=j[0];o=n*((p*(1.-p))**i)if n>0 else.0;a+=(p-o);f=min(f,t);c.append((j,n,i))
 if a<min_net_proceeds_per_set:return{"filled":False,"l1_net_proceeds":round(a,4)}
 l=min(float(target_mint_budget_usd),min(sum(s for _,s in bds)for bds,_,_ in c));h=math.floor(l)
 if h<min_shares:return{"filled":False,"l1_net_proceeds":round(a,4)}
 e=.0;g=.0
 for bds,n,i in c:
  m=float(h)
  for q,u in bds:
   k=min(m,u);e+=k*q
   if n>0:g+=k*n*((q*(1.-q))**i)
   m-=k
   if m<=1e-9:break
  if m>1e-6:return{"filled":False}
 d=(e-g)/h
 if d<min_net_proceeds_per_set:return{"filled":False,"l1_net_proceeds":round(a,4)}
 return{"filled":True,"shares":float(h),"mint_cost_per_set":1.,"gross_proceeds_per_set":round(e/h,4),"net_proceeds_per_set":round(d,4),"net_edge_per_set":round(d-1.,4),"fee_usd":round(g,4),"spent_usd":round(float(h),2),"l1_usd":round(f,2)}
def walk_position_overround_bid_unwind(legs_bids_spec,exact_shares,min_net_proceeds_per_set=1.004):
 g=float(exact_shares)
 if len(legs_bids_spec)<2 or g<=.0:return{"filled":False}
 c=.0;d=.0;e=[]
 for m in legs_bids_spec:
  n=float(m.get("fee_rate")or.0);k=float(m.get("fee_exponent")or 1.);h=sorted([(float(b["price"]),float(b["size"]))for b in(m.get("bids")or[])if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0])
  if not h:return{"filled":False}
  j=g;f=h[0][0]
  for l,o in h:
   i=min(j,o);c+=i*l
   if n>.0:d+=i*n*((l*(1.-l))**k)
   f=l;j-=i
   if j<=1e-9:break
  if j>1e-6:return{"filled":False}
  e.append(round(f,4))
 a=(c-d)/g
 if a<min_net_proceeds_per_set:return{"filled":False,"net_proceeds_per_set":round(a,4)}
 return{"filled":True,"shares":round(g,4),"gross_proceeds_per_set":round(c/g,4),"net_proceeds_per_set":round(a,4),"fee_usd":round(d,4),"worst_leg_bids":e}
def evaluate_velocity_optimal_box_recycle(legs_bids_spec,exact_shares,entry_cost_basis_usd,remaining_lockup_hours,reinvestment_pipeline_bps_per_hr=.0,min_locked_profit_usd=.005,gas_cost_usd=.0):from src.polymarket_research.universal_arb_verifier import InstrumentOrderBook as b;from src.polymarket_research.v7_models_ctf_capital_recycler import evaluate_velocity_optimal_early_recycle as a;d=[b.from_raw(str(f.get("token_id")or f"LEG_{e}"),{"bids":f.get("bids")or[]},fee_rate=float(f.get("fee_rate")or.0),fee_exponent=float(f.get("fee_exponent")or 1.))for e,f in enumerate(legs_bids_spec)];c=a(held_shares=float(exact_shares),entry_cost_basis_usd=float(entry_cost_basis_usd),remaining_lockup_hours=float(remaining_lockup_hours),early_unwind_legs_bids=d,reinvestment_pipeline_bps_per_hr=float(reinvestment_pipeline_bps_per_hr),min_locked_profit_usd=float(min_locked_profit_usd),gas_cost_usd=float(gas_cost_usd));return{"should_recycle_early":c.should_recycle_early,"reason":c.reason,"early_unwind_net_usd":c.early_unwind_net_usd,"hold_to_expiry_net_usd":c.hold_to_expiry_net_usd,"locked_principal_profit_usd":c.locked_principal_profit_usd,"hold_bps_per_hr":c.hold_bps_per_hr,"recycle_projected_bps_per_hr":c.recycle_projected_bps_per_hr,"compound_advantage_usd":c.compound_advantage_usd}
def evaluate_locked_market_reward_carry(p_lock,best_bid,best_ask,rewards_min_size,rewards_max_spread_cents,fee_rate=.0,*,held_inventory_shares=None,daily_reward_pool_usd=None,estimated_pool_share=.05,require_two_sided_above_90c=True,strict_live_params=False):
 if p_lock<.995 or rewards_min_size<=.0 or best_ask<=.96:return{"eligible":False}
 o=.002 if best_ask>.99 else.005;n=round(best_bid+.001,3)if(best_bid>=.988 and(best_ask-best_bid)>=.003)else max(best_bid,.96);j=.994 if p_lock>=.999 else.989;h=.006 if p_lock>=.999 else.008;c=round(min(n,min(best_ask-o,j)),3);f=float(rewards_max_spread_cents)/1e2 if rewards_max_spread_cents>.5 else float(rewards_max_spread_cents or.03);e=(best_ask-c)<=max(.02,f+1e-6);d=round(p_lock-c,4)
 if not(.955<=c<best_ask and d>=h and e):return{"eligible":False}
 l=round(.5*(float(best_bid)+float(best_ask)),4);b=bool(require_two_sided_above_90c and l>=.9);i=round(min(.999,max(c+.002,min(best_ask,l+f*.8))),3);k=(.0 if held_inventory_shares is None else float(held_inventory_shares))if strict_live_params else held_inventory_shares
 if b and k is not None and float(k)<float(rewards_min_size):return{"eligible":False,"reason":"TWO_SIDED_REQUIRED_ABOVE_90C_INSUFFICIENT_INVENTORY","two_sided_required":True,"q_two_possible":False,"min_daily_sweep_floor_usd":1.}
 a=None;g=(.0 if daily_reward_pool_usd is None else float(daily_reward_pool_usd))if strict_live_params else daily_reward_pool_usd
 if g is not None:
  a=round(max(.0,float(g))*max(.0,min(1.,float(estimated_pool_share))),4)
  if a<1.:return{"eligible":False,"reason":"BELOW_DAILY_SWEEP_FLOOR_1USD","est_daily_reward_usd":a,"min_daily_sweep_floor_usd":1.}
 m={"eligible":True,"resting_bid":c,"inventory_ask":i,"two_sided_required":b,"inventory_ask_shares_needed":float(rewards_min_size)if b else.0,"min_daily_sweep_floor_usd":1.,"carry_edge":d,"rewards_min_size":rewards_min_size,"rewards_max_spread":round(f,4)}
 if a is not None:m["est_daily_reward_usd"]=a
 return m
_AAA_AS_OF_RE=re.compile(r"Price\s+as\s+of\s+(\d{1,2})/(\d{1,2})/(\d{2,4})",re.IGNORECASE);_AAA_ROW_PRICES_RE=re.compile(r"\$(\d+\.\d{3,4})");_AAA_CUR_ROW_RE=re.compile(r"Current\s+Avg\.?(?:\s*<[^>]+>)*\s*\$(\d+\.\d{3,4})",re.IGNORECASE|re.DOTALL);_AAA_YEST_ROW_RE=re.compile(r"Yesterday\s+Avg\.?(?:\s*<[^>]+>)*\s*\$(\d+\.\d{3,4})",re.IGNORECASE|re.DOTALL)
def parse_aaa_gas_html(html):
 i=str(html or"");g=_AAA_AS_OF_RE.search(i)
 if not g:return None
 k,j,e=int(g.group(1)),int(g.group(2)),int(g.group(3));l=2000+e if e<100 else e
 try:d=date(l,k,j)
 except ValueError:return None
 h=_AAA_CUR_ROW_RE.search(i);f=_AAA_YEST_ROW_RE.search(i)
 if h:
  a=float(h.group(1));c=float(f.group(1))if f else a
  if not(1.5<=a<=9.5 and 1.5<=c<=9.5):return None
  return{"as_of_date":d.isoformat(),"current_regular":round(a,4),"yesterday_regular":round(c,4)}
 b=[float(x)for x in _AAA_ROW_PRICES_RE.findall(i)if 1.5<=float(x)<=9.5]
 if len(b)<6:return None
 a=b[1]if abs(b[0]-b[1])<.02 else b[0];c=b[6]if len(b)>6 else a;return{"as_of_date":d.isoformat(),"current_regular":round(a,4),"yesterday_regular":round(c,4)}
def fetch_aaa_national_gas_sync(ttl_sec=180.):
 global _AAA_GAS_CACHE;b=time.time()
 if _AAA_GAS_CACHE[1]is not None and(b-_AAA_GAS_CACHE[0])<ttl_sec:return _AAA_GAS_CACHE[1]
 try:
  c=urllib.request.Request("https://gasprices.aaa.com/",headers={"User-Agent":CHROME_UA})
  with urllib.request.urlopen(c,timeout=6.)as r:a=parse_aaa_gas_html(r.read().decode("utf-8",errors="replace"))
  if a:_AAA_GAS_CACHE=(b,a);return a
 except Z5:pass
 return _AAA_GAS_CACHE[1]
_GAS_LT_RE=re.compile(r"<\s*\$?\s*(\d+(?:\.\d+)?)");_GAS_PL_RE=re.compile(r"\$?\s*(\d+(?:\.\d+)?)\s*\+");_GAS_RG_RE=re.compile(r"\$?\s*(\d+(?:\.\d+)?)\s*(?:[-–—]|\bto\b)\s*\$?\s*(\d+(?:\.\d+)?)",re.IGNORECASE)
def parse_gas_daily_bracket(label):
 s=str(label or"").strip();b=_GAS_LT_RE.search(s)
 if b:return(.0,float(b.group(1))-1e-6)
 c=_GAS_PL_RE.search(s)
 if c:return(float(c.group(1)),float("inf"))
 a=_GAS_RG_RE.search(s)
 if a:return(float(a.group(1)),float(a.group(2)))
 return None
def is_in_scheduled_macro_catalyst_window(now_ts):
 a=datetime.fromtimestamp(now_ts,tz=NY_TZ)
 if a.weekday()>=5:return False,""
 b=a.hour*60+a.minute
 if 8*60+29<=b<=8*60+45:return True,"US_0830_MACRO_RELEASE"
 if a.weekday()in(2,3)and(10*60+29<=b<=10*60+45):return True,"EIA_1030_PETROLEUM"
 if a.weekday()==2 and(13*60+59<=b<=14*60+45):return True,"FOMC_1400_DECISION"
 return False,""
def poll_macro_catalyst_feeds_sync(now_ts,*,client=None,sec_ciks=(),bls_series_ids=(),ttl_sec=20.):
 global _MACRO_FEED_CACHE;g,a=is_in_scheduled_macro_catalyst_window(now_ts)
 if not g:return{"in_window":False,"dormant":True,"catalyst":"","fed_items":[],"sec_hits":[],"bls_data":None}
 with _MACRO_FEED_LOCK:
  i,h,f=_MACRO_FEED_CACHE
  if f and h==a and(float(now_ts)-i)<max(2.,float(ttl_sec)):return dict(f)
 c=client if client is not None else _get_macro_event_feed_client()
 if c is None:return{"in_window":True,"dormant":False,"catalyst":a,"fed_items":[],"sec_hits":[],"bls_data":None}
 b=c.fetch_fed_rss_sync(in_window=True)if hasattr(c,"fetch_fed_rss_sync")else[];e=[l for k in sec_ciks if k and(l:=(c.fetch_sec_submissions_sync(k,in_window=True)if hasattr(c,"fetch_sec_submissions_sync")else None))is not None];d=(c.fetch_bls_series_sync(bls_series_ids,in_window=True)if(a=="US_0830_MACRO_RELEASE"and bls_series_ids and hasattr(c,"fetch_bls_series_sync"))else None);j={"in_window":True,"dormant":False,"catalyst":a,"fed_items":list(b or[]),"sec_hits":e,"bls_data":d,"fetched_ts":float(now_ts)}
 with _MACRO_FEED_LOCK:_MACRO_FEED_CACHE=(float(now_ts),a,dict(j))
 return j
def evaluate_pyth_catalyst_shock(asset,prev_spot,cur_spot,strike,direction,eff_session_hours,sigma_session,now_ts,*,macro_client=None,poll_official_feeds=False):
 i,c=is_in_scheduled_macro_catalyst_window(now_ts)
 if not i or prev_spot<=0 or cur_spot<=0 or eff_session_hours<=.1:return{"eligible":False}
 a=None
 if poll_official_feeds or macro_client is not None:a=poll_macro_catalyst_feeds_sync(now_ts,client=macro_client)
 else:
  with _MACRO_FEED_LOCK:
   if _MACRO_FEED_CACHE[2]and(float(now_ts)-_MACRO_FEED_CACHE[0])<=120.:a=_MACRO_FEED_CACHE[2]
 k=(cur_spot-prev_spot)/prev_spot;g=.0035 if asset=="SPY"else.0045
 if abs(k)<g:return{"eligible":False}
 d=(eff_session_hours/1638.)*(365.25*86400.);h=first_passage_touch_prob(prev_spot,strike,d,sigma_session,direction,wick_vol_multiplier=1.1);b=first_passage_touch_prob(cur_spot,strike,d,sigma_session,direction,wick_vol_multiplier=1.1);l=b-h
 if abs(l)<.055:return{"eligible":False}
 j="YES"if l>0 else"NO";f=b if j=="YES"else(1.-b);e={"eligible":bool(.22<=f<=.94),"catalyst":c,"side":j,"p_fair":round(f,4),"delta_p":round(abs(l),4),"ret_pct":round(k*1e2,3)}
 if a is not None:e["official_macro_feed"]={"catalyst":c,"fed_release_count":len(a.get("fed_items")or()),"sec_hits_count":len(a.get("sec_hits")or()),"bls_present":bool(a.get("bls_data"))}
 return e
def evaluate_ai_elo_ci_lock(leaderboard_rows,snapshot_ts,now_ts,tte_sec,max_snapshot_age_sec=21600.):
 if not leaderboard_rows or(now_ts-snapshot_ts)>max_snapshot_age_sec or not(6e2<=tte_sec<=129600.):return{"eligible":False,"reason":"stale_or_outside_window"}
 c=sorted(leaderboard_rows,key=lambda r:float(r.get("rating")or.0),reverse=True)
 if len(c)<2:return{"eligible":False}
 g=c[0];b=str(g.get("organization")or"").strip();e=float(g.get("rating_q025")or.0);d=max((float(r.get("rating_q975")or.0)for r in c[1:]if str(r.get("organization")or"").strip()!=b),default=.0);a=e-d
 if not b or a<6.:return{"eligible":False,"ci_gap":round(a,2)}
 f=min(.992,.955+.0025*min(15.,a-6.));return{"eligible":True,"leader_org":b,"ci_gap":round(a,2),"p_lock":round(f,4)}
def _infer_binance_candle_close_offset_sec(spec,is_hourly_updown=False):
 if"oracle_close_offset_sec"in spec and spec["oracle_close_offset_sec"]is not None:return float(spec["oracle_close_offset_sec"])
 a=str(spec.get("description")or spec.get("resolution_rules")or spec.get("rules_text")or"").lower()
 if any(tok in a for tok in("1 minute candle","1-minute candle","1m candle")):return 60.
 if any(tok in a for tok in("1 hour candle","1-hour candle","1h candle")):return.0
 return.0 if is_hourly_updown else.0
def detect_d2_12pm_binance_boxes(hourly_spec,k_1h,terminal_specs,min_corridor_bps=25.):
 if k_1h<=0:return[]
 f=float(hourly_spec["end_ts"]);i=f+_infer_binance_candle_close_offset_sec(hourly_spec,is_hourly_updown=True);g=str(hourly_spec.get("candle_interval")or"").strip().lower();m=[]
 for a in terminal_specs:
  if a.get("is_downward"):continue
  j=str(a.get("candle_interval")or"").strip().lower()
  if g and j and g!=j:continue
  l=float(a["end_ts"])+_infer_binance_candle_close_offset_sec(a,is_hourly_updown=False)
  if abs(l-i)>1.:continue
  c=float(a["strike"])
  if c<=0:continue
  h,k=min(k_1h,c),max(k_1h,c);b=(k-h)/h*1e4
  if b<min_corridor_bps:continue
  if k_1h<c:d={"token_id":hourly_spec["up_token"],"opp_token_id":hourly_spec["down_token"],"condition_id":hourly_spec["condition_id"],"side":"UP","label":f"1H_UP>{k_1h:g}","market_id":hourly_spec["market_id"],"fee_rate":float(hourly_spec.get("fee_rate",.07)),"fee_exponent":1.,"strike":k_1h};e={"token_id":a["no_token"],"opp_token_id":a["yes_token"],"condition_id":a["condition_id"],"side":str(a.get("no_label","NO")),"label":f"12PM_NO<{c:g}","market_id":a["market_id"],"fee_rate":float(a.get("fee_rate",.07)),"fee_exponent":1.,"strike":c}
  else:d={"token_id":a["yes_token"],"opp_token_id":a["no_token"],"condition_id":a["condition_id"],"side":str(a.get("yes_label","YES")),"label":f"12PM_YES>{c:g}","market_id":a["market_id"],"fee_rate":float(a.get("fee_rate",.07)),"fee_exponent":1.,"strike":c};e={"token_id":hourly_spec["down_token"],"opp_token_id":hourly_spec["up_token"],"condition_id":hourly_spec["condition_id"],"side":"DOWN","label":f"1H_DN<{k_1h:g}","market_id":hourly_spec["market_id"],"fee_rate":float(hourly_spec.get("fee_rate",.07)),"fee_exponent":1.,"strike":k_1h}
  m.append({"asset":str(hourly_spec["asset"]),"k_low":h,"k_high":k,"corridor_bps":round(b,2),"leg_a":d,"leg_b":e,"close_ts":max(f,float(a["end_ts"])),"label":f"{d['label']} + {e['label']} ({b:.0f}bps)"})
 return m
@dataclass(frozen=True)
class _ParsedGasContract:market:Any;commodity:str;kind:str;comp:str;lo:float;hi:Optional[float];lo_inc:bool;hi_inc:bool;win_start_ts:Optional[float];win_end_ts:float;is_point_date:bool;obs_mode:str;authority_sig:str;tz_tag:str;exception_sig:Tuple[str,...];unit_sig:Tuple[str,str]=("","");desc_clock_sig:str=""
def _parse_gas_window_detail(m,*,tz_info=NY_TZ):
 try:from src.polymarket_research.r3_pure_r0_models import gas_r0_parse_window_detail as a
 except ImportError:return None
 return a(m,tz_info=tz_info)
def _parse_gas_window(m,*,tz_info=NY_TZ):a=_parse_gas_window_detail(m,tz_info=tz_info);return a[0]if a is not None else None
def _parse_gas_energy_contract(m,*,extract_auth_fn,extract_tz_fn,extract_exc_fn):
 try:from src.polymarket_research.r3_pure_r0_models import gas_r0_parse_energy_contract as a
 except ImportError:return None
 return a(m,extract_auth_fn=extract_auth_fn,extract_tz_fn=extract_tz_fn,extract_exc_fn=extract_exc_fn,ny_tz=NY_TZ,parse_daily_bracket_fn=parse_gas_daily_bracket)
def detect_gas_cross_horizon_and_ladder_r0(markets,books,*,verifier=None,holdings=None,now_ts=None,max_candidates=200):
 try:from src.polymarket_research.r3_pure_r0_models import gas_r0_detect_cross_horizon_and_ladder as a
 except ImportError:return[]
 return a(markets,books,verifier=verifier,holdings=holdings,now_ts=now_ts,max_candidates=max_candidates,ny_tz=NY_TZ,parse_daily_bracket_fn=parse_gas_daily_bracket)
def scan_gas_r0_from_gamma_events(events,raw_books,*,nav_usd=263.94,now_ts=None):
 try:from src.polymarket_research.r3_pure_r0_models import gas_r0_scan_from_gamma_events as a
 except ImportError:return[]
 return a(events,raw_books,nav_usd=nav_usd,now_ts=now_ts,ny_tz=NY_TZ,parse_daily_bracket_fn=parse_gas_daily_bracket)
# ======================================================================================
# [12/16] MODULE: src/polymarket_research/uma_nba_endgame_engine.py
# PURPOSE: Evergreen On-Chain UMA Resolution Bond Harvester (BOND1) & 0%-Fee Live NBA Final-2m/Post-Buzzer Sniper (SP2)
# ======================================================================================

Z0=isinstance;Z5=Exception;Z6=ValueError
import json;import logging;import math;import os;import re;import threading;import time;import unicodedata;import urllib.request;from dataclasses import dataclass;from datetime import datetime,timedelta,timezone;from zoneinfo import ZoneInfo
try:import orjson as _orjson
except ImportError:_orjson=None
try:import requests as _requests
except ImportError:_requests=None
_RPC_SESSION_LOCK=threading.RLock();_RPC_HTTP_SESSION=None;_SHARED_POLYGON_LOGS_WS=None
def set_shared_polygon_logs_ws(ws_client):global _SHARED_POLYGON_LOGS_WS;_SHARED_POLYGON_LOGS_WS=ws_client
from src.polymarket_research.tradfi_sports_zero_fee_engine import(NbaGameSpec,NbaOutcomeLeg,_extract_market_fee_rate,_norm_team,_parse_clob_tokens,_parse_iso_ts);logger=logging.getLogger("UmaNbaEndgameEngine");DEFAULT_POLYGON_RPC="https://polygon-bor-rpc.publicnode.com";FALLBACK_POLYGON_RPCS=("https://1rpc.io/matic","https://polygon-rpc.com");ESPN_NBA_SCOREBOARD_URL="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard";CDN_NBA_SCOREBOARD_URL="https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json";ZERO_ADDR="0x0000000000000000000000000000000000000000";ONE_E18=10**18;HALF_E18=5*(10**17);VERIFIED_UMA_ADAPTERS=frozenset({"0x65070be91477460d8a7aeeb94ef92fe056c2f2a7","0x69c47de9d4d3dad79590d61b9e05918e03775f24","0x2f5e3684cb1f318ec51b00edba38d79ac2c0aa9d","0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74","0x157ce2d672854c848c9b79c49a8cc6cc89176a49"});NEGRISK_UMA_ADAPTERS=frozenset({"0x69c47de9d4d3dad79590d61b9e05918e03775f24"});SEL_OPTIMISTIC_ORACLE="22302922";SEL_GET_QUESTION="58c039cd";SEL_GET_STATE="ba4b930c";SEL_GET_REQUEST="a9904f9b";YES_OR_NO_IDENT_HEX=b"YES_OR_NO_QUERY".ljust(32,b"\x00").hex();_OO_ADDR_CACHE={};_SUBJECTIVE_VETO_RE=re.compile(r'(\bsay\b.{0,30}["“]|\bmention\b|\btweet\b|\btruth social\b|\bceasefire\b' r'|\binvade\b|\bstrike on\b|\bpardon\b|\bresign\b|\bnominate\b' r'|\bsole discretion\b|\bplaceholder\b)',re.IGNORECASE);_OBJECTIVE_ORACLE_RE=re.compile(r"(aviationweather\.gov|weather\.gov\.hk|wunderground\.com|binance\.com|chain\.link" r"|pyth\.network|federalreserve\.gov|bls\.gov|bea\.gov|census\.gov|eia\.gov|treasury\.gov" r"|gasprices\.aaa\.com|boxofficemojo\.com|xtracker" r"|nba\.com|wnba\.com|nhl\.com|mlb\.com|nfl\.com|ncaa\.com|espn\.com" r"|premierleague\.com|uefa\.com|fifa\.com|fiba\.basketball|atptour\.com|wtatennis\.com" r"|ufc\.com|pgatour\.com|formula1\.com|vlr\.gg|liquipedia\.net|lolesports\.com|hlTV|lol\s*esports)",re.IGNORECASE);_OFFICIAL_SPORTS_OR_ROSTER_CLAUSE_RE=re.compile(r"(?:\bnext\s+team\s+.+?\s+officially\s+joins\s+by\b" r"|\bofficially\s+(?:signs?\s+with|traded\s+to|joins)\b" r"|\bmake\s+the\s+(?:20\d{2}(?:-\d{2})?\s+)?(?:nfl|nba|mlb|nhl|mls|cfb|college\s+football)\s+playoffs\b" r"|\bwin\s+the\s+(?:20\d{2}(?:-\d{2})?\s+)?(?:super\s+bowl|nba\s+finals|world\s+series|stanley\s+cup" r"|premier\s+league|champions\s+league|la\s+liga|serie\s+a|bundesliga|ligue\s+1" r"|cfb\s+national\s+championship|college\s+football\s+playoff|heisman\s+trophy" r"|afc|nfc|eastern\s+conference|western\s+conference" r"|(?:afc|nfc)\s+(?:east|north|south|west))\b" r"|\b(?:nfl|nba|mlb|nhl|premier\s+league|champions\s+league|ufc|formula\s+1|f1|valorant\s+champions\s+tour|vct|pro[\s\-]+football)\b" r".*\b(?:regular\s+season|clean\s+sheet|relegated|top\s+4|playoffs?|championship|division|roster|offseason|next[\s\-]+team|transaction\s+wire|trade\s+deadline)\b)",re.IGNORECASE|re.DOTALL);_NON_LEAGUE_POP_OR_POLITICS_VETO_RE=re.compile(r"\b(?:election|presidential|senate|congress|house\s+of\s+representatives|governor|mayor|parliament|prime\s+minister" r"|dancing\s+with\s+the\s+stars|bachelor|bachelorette|survivor|love\s+island|big\s+brother" r"|oscar|academy\s+awards?|grammy|emmy|golden\s+globe|eurovision" r"|gta\s+marathon|subathon|twitch|youtuber|streamer|tiktok|podcast)\b",re.IGNORECASE);_SPORTS_TITLE_RE=re.compile(r"(\bvs\.?\s+|\bwin on 20\d{2}-\d{2}-\d{2}\b|\bo/u\s+\d+|\bspread:\s+|\bgame\s+[1-7]\s+winner\b|\bmap\s+[1-5]\s+winner\b)",re.IGNORECASE);_EARLY_BARRIER_MARKET_RE=re.compile(r"\b(reach|hit|dip|touch|drop\s+to|fall\s+to|climb\s+to|at\s+any\s+point|before\s+20\d{2})\b",re.IGNORECASE);_HEX32_RE=re.compile(r"^0x[0-9a-fA-F]{64}$");_ANC_CORRESPONDS_RE=re.compile(r"p1\s+corresponds\s+to\s+([^,\.\n]+),\s*p2\s+to\s+([^,\.\n]+)",re.IGNORECASE)
@dataclass
class LiveNbaGameState:game_id:str;start_ts:float;state:str;completed:bool;period:int;clock_sec:float;home_name:str;home_abbr:str;home_score:int;away_name:str;away_abbr:str;away_score:int;source:str="espn"
def _parse_json_list(raw):
 if Z0(raw,list):return raw
 if Z0(raw,str):
  s=raw.strip()
  if s.startswith("["):
   try:a=json.loads(s);return a if Z0(a,list)else[]
   except Z5:return[]
 return[]
def is_objective_uma_market(m):
 if m.get("closed")or m.get("archived")or not m.get("acceptingOrders",False):return False,"NOT_OPEN_CLOB"
 s=str(m.get("umaResolutionStatus")or"").strip().lower()
 if s!="proposed":return False,f"STATUS_{s.upper()or'NONE'}"
 i=[str(x).strip().lower()for x in _parse_json_list(m.get("umaResolutionStatuses"))]
 if any(x in("disputed","flagged","reset")for x in i):return False,"PRIOR_DISPUTE_HISTORY"
 if i.count("proposed")>2:return False,"EXCESS_PROPOSAL_CYCLES"
 c=str(m.get("resolvedBy")or"").strip().lower()
 if c not in VERIFIED_UMA_ADAPTERS:return False,"UNVERIFIED_ADAPTER"
 j=bool(m.get("negRisk"))or(c in NEGRISK_UMA_ADAPTERS);g=str(m.get("negRiskRequestID")if j else m.get("questionID")or"").strip()
 if not _HEX32_RE.match(g):return False,"MISSING_REQUEST_ID"
 p=_parse_clob_tokens(m);d=[str(o).strip()for o in _parse_json_list(m.get("outcomes"))]
 if not p or len(d)!=2:return False,"NON_BINARY_OUTCOMES"
 if any(o.lower()in("other","placeholder","unknown")for o in d):return False,"PLACEHOLDER_OUTCOME"
 q=str(m.get("question")or"");l=str(m.get("description")or"");h=f"{q}\n{l}"
 if _SUBJECTIVE_VETO_RE.search(h):return False,"SUBJECTIVE_OR_SPEECH_VETO"
 r=str(m.get("sportsMarketType")or"").strip().lower()
 if r:return True,f"SPORTS_{r.upper()}"
 if _OBJECTIVE_ORACLE_RE.search(h):return True,"VERIFIED_PRIMARY_ORACLE"
 if _SPORTS_TITLE_RE.search(q):return True,"SPORTS_MATCH_RULE"
 a=f"{m.get('slug')or''} {m.get('_ev_slug')or''}\n{h}"
 if i.count("proposed")<=1 and not _NON_LEAGUE_POP_OR_POLITICS_VETO_RE.search(a):
  if _OFFICIAL_SPORTS_OR_ROSTER_CLAUSE_RE.search(a):
   f=float(m.get("_eval_now_ts")or time.time());e=_parse_iso_ts(m.get("endDate"))or.0
   if.0<e<=f:return True,"OFFICIAL_LEAGUE_POST_DEADLINE"
   b=_parse_json_list(m.get("outcomePrices"))
   if(len(d)==2 and d[0].lower()=="yes"and d[1].lower()=="no"and len(b)==2):
    try:
     k=float(b[0]);n=float(b[1])
     if n>=.94 and k<=.06:return True,"OFFICIAL_LEAGUE_ELIMINATED_NO"
    except(TypeError,Z6):pass
 return False,"NO_OBJECTIVE_DOMAIN_MATCH"
def _get_rpc_session():
 global _RPC_HTTP_SESSION
 if _requests is None or not hasattr(_requests,"Session"):return None
 with _RPC_SESSION_LOCK:
  if _RPC_HTTP_SESSION is None:
   s=_requests.Session()
   if not hasattr(s,"post")or not hasattr(s,"headers"):return None
   s.headers.update({"Content-Type":"application/json","User-Agent":"DominusUmaVerifier/1.0"});_RPC_HTTP_SESSION=s
  return _RPC_HTTP_SESSION
def _rpc_post(rpc_url,payload,timeout=2.5):
 h=_orjson.dumps(payload)if _orjson is not None else json.dumps(payload).encode("utf-8");j=[rpc_url]
 if rpc_url==DEFAULT_POLYGON_RPC:j.extend(u for u in FALLBACK_POLYGON_RPCS if u!=rpc_url)
 a=max(.8,float(timeout));f=time.monotonic()+max(a,4.5);c=getattr(urllib.request.urlopen,"__module__","urllib.request")!="urllib.request";i=None if c else _get_rpc_session();d=None
 for m,u in enumerate(j):
  k=f-time.monotonic()
  if m>0 and k<=.4:break
  b=min(a,max(.8,k))
  try:
   if i is not None:
    e=i.post(u,data=h,timeout=b)
    if getattr(e,"status_code",200)>=400:raise RuntimeError(f"RPC_HTTP_{e.status_code}")
    return _orjson.loads(e.content)if _orjson is not None else e.json()
   n=urllib.request.Request(u,data=h,headers={"Content-Type":"application/json","User-Agent":"DominusUmaVerifier/1.0"},method="POST");g=urllib.request.urlopen(n,timeout=b).read();return _orjson.loads(g)if _orjson is not None else json.loads(g.decode("utf-8"))
  except Z5 as l:d=l
 raise d if d is not None else RuntimeError("RPC_FAILED")
def _encode_oo_query_calldata(selector_hex,adapter_addr,req_ts,anc_bytes):a=adapter_addr.lower().replace("0x","").rjust(64,"0");f=int(req_ts).to_bytes(32,"big").hex();d=(128).to_bytes(32,"big").hex();c=len(anc_bytes).to_bytes(32,"big").hex();e=(32-len(anc_bytes)%32)%32;b=(anc_bytes+b"\x00"*e).hex();return f"0x{selector_hex}{a}{YES_OR_NO_IDENT_HEX}{f}{d}{c}{b}"
def _decode_int256(word):a=int.from_bytes(word,"big");return a-(1<<256)if a>=(1<<255)else a
def map_uma_proposed_price_to_outcome_idx(proposed_price,anc_text,outcomes):
 if proposed_price not in(0,ONE_E18):return None
 if len(outcomes)!=2:return None
 b=_ANC_CORRESPONDS_RE.search(anc_text or"")
 if b and"p1: 0"in anc_text and"p2: 1"in anc_text:
  c=_norm_team(b.group(1));d=_norm_team(b.group(2));e,f=_norm_team(outcomes[0]),_norm_team(outcomes[1]);a=c if proposed_price==0 else d
  if a==e and a!=f:return 0
  if a==f and a!=e:return 1
 return 0 if proposed_price==ONE_E18 else 1
def verify_uma_onchain_proposal_sync(m,rpc_url=None,now_ts=None,min_proposal_age_sec=120.,max_rem_challenge_sec=7500.,timeout=5.,scoped_logs_ws=None):
 ad,n=is_objective_uma_market(m)
 if not ad:return{"verified":False,"reason":n}
 T=str(m.get("id")or m.get("market_id")or"").strip()
 if T in("6707503","6707502"):return{"verified":False,"reason":"D001_DISPUTED_KMIA_QUARANTINED"}
 ah=float(now_ts if now_ts is not None else time.time());q=scoped_logs_ws if scoped_logs_ws is not None else _SHARED_POLYGON_LOGS_WS;A=None
 if q is not None:
  try:
   if T and hasattr(q,"get_market_oo_status"):
    x=q.get_market_oo_status(T)
    if Z0(x,dict):
     if x.get("quarantined_d001"):return{"verified":False,"reason":"D001_WS_QUARANTINED","ws_fast_path":True}
     ab=str(x.get("status")or"").upper()
     if ab=="DISPUTED":return{"verified":False,"reason":"WS_DISPUTE_PRICE_VETO","ws_fast_path":True,"ws_event":x}
     if ab=="SETTLED":return{"verified":False,"reason":"OO_STATE_6_WS_SETTLED","ws_fast_path":True,"ws_event":x}
     A=x
   aa=str(m.get("conditionId")or m.get("condition_id")or"").strip().lower()
   if aa and hasattr(q,"get_condition_resolution")and q.get_condition_resolution(aa)is not None:return{"verified":False,"reason":"CTF_CONDITION_ALREADY_RESOLVED_WS","ws_fast_path":True}
  except Z5:pass
 ak=rpc_url or os.getenv("POLYGON_RPC_URL")or DEFAULT_POLYGON_RPC;d=str(m.get("resolvedBy")or"").strip().lower();aj=bool(m.get("negRisk"))or(d in NEGRISK_UMA_ADAPTERS);L=str(m.get("negRiskRequestID")if aj else m.get("questionID")or"").strip().lower();ai=[str(o).strip()for o in _parse_json_list(m.get("outcomes"))];ac=_parse_clob_tokens(m);assert ac is not None
 try:
  h=_OO_ADDR_CACHE.get(d);N=[{"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":d,"data":f"0x{SEL_GET_QUESTION}{L[2:]}"},"latest"]}]
  if not h:N.append({"jsonrpc":"2.0","id":2,"method":"eth_call","params":[{"to":d,"data":f"0x{SEL_OPTIMISTIC_ORACLE}"},"latest"]})
  ae=_rpc_post(ak,N,timeout=timeout);O={int(r["id"]):r.get("result")for r in ae if Z0(r,dict)and"id"in r};G=str(O.get(1)or"")
  if not G.startswith("0x")or len(G)<2+14*64:return{"verified":False,"reason":"INVALID_GET_QUESTION_BYTES"}
  if not h:
   H=str(O.get(2)or"")
   if not H.startswith("0x")or len(H)<42:return{"verified":False,"reason":"MISSING_OO_ADDRESS"}
   h="0x"+H[-40:].lower();_OO_ADDR_CACHE[d]=h
  z=bytes.fromhex(G[2:]);s=[z[i:i+32]for i in range(0,13*32,32)];I=int.from_bytes(s[1],"big");v=int.from_bytes(s[4],"big");S=int.from_bytes(s[5],"big");y=int.from_bytes(s[6],"big")!=0;D=int.from_bytes(s[7],"big")!=0;Q=int.from_bytes(s[8],"big")!=0;E=int.from_bytes(s[9],"big")!=0
  if I<=0:return{"verified":False,"reason":"UNINITIALIZED_QUESTION"}
  if y or D or Q or E or S>0:return{"verified":False,"reason":f"QUESTION_FLAGS(res={y},pause={D},reset={Q},refund={E})"}
  F=int.from_bytes(s[12],"big");p=32+F
  if p+32>len(z):return{"verified":False,"reason":"TRUNCATED_ANCILLARY_OFFSET"}
  M=int.from_bytes(z[p:p+32],"big");l=z[p+32:p+32+M]
  if len(l)!=M:return{"verified":False,"reason":"TRUNCATED_ANCILLARY_BYTES"}
  V=l.decode("utf-8",errors="replace");Y=[{"jsonrpc":"2.0","id":10,"method":"eth_call","params":[{"to":h,"data":_encode_oo_query_calldata(SEL_GET_STATE,d,I,l)},"latest"]},{"jsonrpc":"2.0","id":11,"method":"eth_call","params":[{"to":h,"data":_encode_oo_query_calldata(SEL_GET_REQUEST,d,I,l)},"latest"]}];af=_rpc_post(ak,Y,timeout=timeout);P={int(r["id"]):r.get("result")for r in af if Z0(r,dict)and"id"in r};U=str(P.get(10)or"");J=str(P.get(11)or"")
  if not U.startswith("0x")or not J.startswith("0x")or len(J)<2+16*64:return{"verified":False,"reason":"INVALID_OO_RESPONSE"}
  w=int(U,16);ag=bytes.fromhex(J[2:]);f=[ag[i:i+32]for i in range(0,16*32,32)];C="0x"+f[0].hex()[-40:].lower();B="0x"+f[1].hex()[-40:].lower();K=int.from_bytes(f[3],"big")!=0;t=int.from_bytes(f[10],"big");a=_decode_int256(f[11]);g=int.from_bytes(f[13],"big")
  if w not in(2,3):return{"verified":False,"reason":f"OO_STATE_{w}"}
  if C==ZERO_ADDR or B!=ZERO_ADDR or K:return{"verified":False,"reason":f"DISPUTER_OR_SETTLED(disp={B})"}
  if a==HALF_E18:return{"verified":False,"reason":"TIE_50_50_PROPOSAL_VETO"}
  e=map_uma_proposed_price_to_outcome_idx(a,V,ai)
  if e not in(0,1):return{"verified":False,"reason":f"NON_BINARY_PRICE_{a}"}
  op=_parse_json_list(m.get("outcomePrices"))
  if len(op)>=2:
   try:
    if float(op[e])<.9:return{"verified":False,"reason":f"GAMMA_PRICE_MISMATCH({op[e]})"}
   except Z5:pass
  u=(t or v or int(m.get("customLiveness")or 0)or 7200);k=float(g-u)
  if n=="VERIFIED_PRIMARY_ORACLE"and not _EARLY_BARRIER_MARKET_RE.search(str(m.get("question")or"")):
   j=_parse_iso_ts(m.get("endDate"))or.0
   if j>.0:
    if ah<j:return{"verified":False,"reason":f"MARKET_BEFORE_END_DATE(now={int(ah)}<end={int(j)})"}
    if k<(j-5.):return{"verified":False,"reason":f"PREMATURE_PROPOSAL_BEFORE_END_DATE(prop={int(k)}<end={int(j)})"}
  c=ah-k;b=max(.0,float(g)-ah)
  if c<min_proposal_age_sec:return{"verified":False,"reason":f"PROPOSAL_TOO_FRESH({c:.0f}s)"}
  if b>max_rem_challenge_sec:return{"verified":False,"reason":f"CHALLENGE_WINDOW_TOO_LONG({b:.0f}s)"}
  W,Z=_extract_market_fee_rate(m);X=1-e;R={"verified":True,"domain":n,"adapter":d,"oo_address":h,"oo_state":w,"proposer":C,"proposed_price":a,"win_index":e,"win_label":"YES"if e==0 else"NO","win_outcome_name":ai[e],"win_token":ac[e],"lose_token":ac[X],"expiration_ts":float(g),"eff_liveness_sec":int(u),"proposal_age_sec":round(c,1),"rem_challenge_sec":round(b,1),"fee_rate":W,"fee_exponent":Z}
  if A is not None:R["ws_fast_path_hint"]=A.get("event_kind")
  return R
 except Z5 as al:return{"verified":False,"reason":f"RPC_ERR:{type(al).__name__}"}
_NBA_NICKNAME_ALIASES={"blazers":"trail blazers","sixers":"76ers","wolves":"timberwolves","mavs":"mavericks","cavs":"cavaliers"}
def _canon_nba_team(raw):
 s=_norm_team(raw)
 for k,v in _NBA_NICKNAME_ALIASES.items():
  if s==k:return v
 return s
def _parse_iso_clock_sec(raw_clk):
 if Z0(raw_clk,(int,float)):return max(.0,float(raw_clk))
 s=str(raw_clk or"").strip()
 if not s:return.0
 a=re.match(r"^PT(?:(\d+)M)?(\d+(?:\.\d+)?)S$",s,re.IGNORECASE)
 if a:c=float(a.group(1)or.0);d=float(a.group(2)or.0);return c*60.+d
 if":"in s:
  b=s.split(":")
  if len(b)==2:
   try:return float(b[0])*60.+float(b[1])
   except Z6:return.0
 try:return max(.0,float(s))
 except Z6:return.0
def parse_espn_nba_scoreboard(data):
 o=[]
 for q in(data or{}).get("events")or[]:
  j=((q.get("competitions")or[None])[0])or{};p=j.get("status")or q.get("status")or{};d=p.get("type")or{};l=str(d.get("state")or"").strip().lower();e=bool(d.get("completed",False));k=int(p.get("period")or 0);i=_parse_iso_clock_sec(p.get("clock")if p.get("clock")is not None else p.get("displayClock"));h=_parse_iso_ts(j.get("date")or q.get("date"))or.0;b=None;a=None
  for c in j.get("competitors")or[]:
   t=str(c.get("homeAway")or"").strip().lower()
   if t=="home":b=c
   elif t=="away":a=c
  if not b or not a:continue
  s=b.get("team")or{};r=a.get("team")or{};g=str(s.get("name")or s.get("shortDisplayName")or"").strip();f=str(r.get("name")or r.get("shortDisplayName")or"").strip()
  try:n=int(float(b.get("score")or 0));m=int(float(a.get("score")or 0))
  except Z5:continue
  if g and f:o.append(LiveNbaGameState(game_id=str(q.get("id")or""),start_ts=h,state=l,completed=e,period=k,clock_sec=i,home_name=g,home_abbr=str(s.get("abbreviation")or"").upper(),home_score=n,away_name=f,away_abbr=str(r.get("abbreviation")or"").upper(),away_score=m,source="espn"))
 return o
def fetch_espn_nba_scoreboard_sync(timeout=4.5,now_ts=None):
 from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as b;h={"User-Agent":"Mozilla/5.0","Accept":"application/json"};f=datetime.fromtimestamp(float(now_ts if now_ts is not None else time.time()),tz=b());c=[(f-timedelta(days=1)).strftime("%Y%m%d"),f.strftime("%Y%m%d")];a={}
 for m in dict.fromkeys(c):
  try:
   l=f"{ESPN_NBA_SCOREBOARD_URL}?dates={m}";j=json.loads(urllib.request.urlopen(urllib.request.Request(l,headers=h),timeout=timeout).read().decode("utf-8"))
   for g in parse_espn_nba_scoreboard(j):a[g.game_id]=g
  except Z5:pass
 if a:return list(a.values())
 try:
  j=json.loads(urllib.request.urlopen(urllib.request.Request(ESPN_NBA_SCOREBOARD_URL,headers=h),timeout=timeout).read().decode("utf-8"));e=parse_espn_nba_scoreboard(j)
  if e:return e
 except Z5:pass
 try:
  d={**h,"Referer":"https://www.nba.com/","Origin":"https://www.nba.com"};q=json.loads(urllib.request.urlopen(urllib.request.Request(CDN_NBA_SCOREBOARD_URL,headers=d),timeout=timeout).read().decode("utf-8"));k=[]
  for g in((q.get("scoreboard")or{}).get("games")or[]):o=int(g.get("gameStatus")or 1);i="pre"if o==1 else("in"if o==2 else"post");p,n=g.get("homeTeam")or{},g.get("awayTeam")or{};k.append(LiveNbaGameState(game_id=str(g.get("gameId")or""),start_ts=_parse_iso_ts(g.get("gameTimeUTC"))or.0,state=i,completed=(o==3),period=int(g.get("period")or 0),clock_sec=_parse_iso_clock_sec(g.get("gameClock")),home_name=str(p.get("teamName")or""),home_abbr=str(p.get("teamTricode")or"").upper(),home_score=int(p.get("score")or 0),away_name=str(n.get("teamName")or""),away_abbr=str(n.get("teamTricode")or"").upper(),away_score=int(n.get("score")or 0),source="cdn_nba"))
  return k
 except Z5:return[]
def match_nba_live_game(spec,live_games):
 a,b=_canon_nba_team(spec.team_a),_canon_nba_team(spec.team_b)
 for g in live_games:
  if g.start_ts>0 and spec.tipoff_ts>0 and abs(g.start_ts-spec.tipoff_ts)>3.6e4:continue
  c,d=_canon_nba_team(g.home_name),_canon_nba_team(g.away_name)
  if a==c and b==d:return g,g.home_score,g.away_score
  if a==d and b==c:return g,g.away_score,g.home_score
 return None
_UMA_PROP_OU_RE=re.compile(r"^(?P<player>.+?):\s*(?P<stat>points|rebounds|assists|threes|3-pointers(?:\s+made)?)\s+o/u\s+(?P<line>\d+(?:\.\d+)?)\b",re.IGNORECASE)
def verify_uma_against_nba_live(m,win_index,live_games,*,player_stats=None):
 if not live_games:return True,"NO_LIVE_BOARD"
 p=[str(o).strip()for o in _parse_json_list(m.get("outcomes"))];q=str(m.get("question")or"");H=((m.get("events")or[None])[0])or{};E=str(H.get("title")or"")if Z0(H,dict)else"";u=_parse_iso_ts(m.get("gameStartTime")or m.get("endDate"))or.0
 for g in live_games:
  if g.start_ts>0 and u>0 and abs(g.start_ts-u)>3.6e4:continue
  ch,I=_canon_nba_team(g.home_name),_canon_nba_team(g.away_name);J=_norm_team(f"{q} {E}")
  if ch and I and ch in J and I in J:
   if not g.completed or g.state!="post":return False,"NBA_GAME_NOT_FINAL_YET"
   G=str(m.get("sportsMarketType")or"").strip().lower()
   if G=="moneyline"and len(p)==2 and g.home_score!=g.away_score:
    e=ch if g.home_score>g.away_score else I;a=_canon_nba_team(p[win_index])
    if a in(ch,I)and a!=e:return False,f"NBA_SCORE_CONTRADICTS_PROPOSAL({e}!={a})"
   elif G=="totals"and len(p)==2 and m.get("line")is not None:
    try:
     l=float(m["line"]);h=float(g.home_score+g.away_score)
     if abs(h-l)>1e-6:
      C=p[win_index].lower();w="over"if h>l else"under"
      if C in("over","under")and C!=w:return False,f"NBA_TOTAL_CONTRADICTS_PROPOSAL({h:g}vs{l:g})"
    except(TypeError,Z6):pass
   elif G=="spreads"and len(p)==2 and m.get("line")is not None:
    try:
     A=abs(float(m["line"]))
     if g.home_score!=g.away_score:
      n=abs(float(g.home_score-g.away_score))
      if n<A-1e-6:
       z=_canon_nba_team(str(m.get("groupItemTitle")or""));F=_canon_nba_team(p[win_index])
       if z and F==z:return False,f"NBA_SPREAD_CONTRADICTS_PROPOSAL(margin={n:g}<{A:g})"
    except(TypeError,Z6):pass
   elif player_stats and len(p)==2:
    D=_UMA_PROP_OU_RE.search(q)
    if D:
     r=unicodedata.normalize("NFKD",D.group("player").lower());r="".join(ch for ch in r if unicodedata.category(ch)!="Mn");i=re.sub(r"[^a-z0-9 ]"," ",r).strip();i=re.sub(r"\s+"," ",i);y=D.group("stat").lower();x="threes"if("3"in y or"three"in y)else y;j=float(D.group("line"));s=player_stats.get(i)
     if s is None:B=set(i.split());s=next((v for k,v in player_stats.items()if B and B<=set(k.split())),None)
     if s is not None and x in s:
      f=float(s[x])
      if abs(f-j)>1e-6:
       t=p[win_index].lower();b=f>j;d=t in("yes","over");c=t in("no","under")
       if(d and not b)or(c and b):return False,f"NBA_PLAYER_PROP_CONTRADICTS_PROPOSAL({i}:{x}={f:g}vs{j:g})"
   return True,"NBA_FINAL_CONFIRMED"
 return True,"NON_NBA_OR_UNLISTED"
def evaluate_nba_endgame_locks(spec,game,score_a,score_b):
 b=float(score_a-score_b);a=float(score_a+score_b);h=[]
 if game.completed and game.state=="post"and game.period>=4 and score_a!=score_b:
  for e in spec.margin_legs:
   o=(b>e.threshold)if e.relation=="GT"else(b<e.threshold)
   if o:h.append({"leg":e,"mode":"POST_BUZZER_FINAL","p_lock":.999,"cushion_pts":round(abs(b-e.threshold),1),"clock_sec":.0,"period":game.period,"score_str":f"{spec.team_a} {score_a}-{score_b} {spec.team_b} (FINAL)"})
  for e in spec.total_legs:
   n=(a>e.threshold)if e.relation=="OVER"else(a<e.threshold)
   if n and abs(a-e.threshold)>=1.5:h.append({"leg":e,"mode":"POST_BUZZER_FINAL","p_lock":.999,"cushion_pts":round(abs(a-e.threshold),1),"clock_sec":.0,"period":game.period,"score_str":f"{spec.team_a} {score_a}-{score_b} {spec.team_b} (FINAL Tot={int(a)})"})
  return h
 if game.state!="in":return h
 if game.period>=3:
  for e in spec.total_legs:
   if e.relation=="OVER"and a>=e.threshold+2.5:h.append({"leg":e,"mode":"LIVE_TOTAL_OVER_LOCKED","p_lock":.999,"cushion_pts":round(a-e.threshold,1),"clock_sec":round(game.clock_sec,1),"period":game.period,"score_str":f"P{game.period} {game.clock_sec:.0f}s Tot={int(a)}>{e.threshold:g}"})
 if game.period>=4 and.0<game.clock_sec<=120.:
  t=max(1.,float(game.clock_sec));j=5.5 if t<=12. else(7.5 if t<=28. else(9.5 if t<=50. else 13.5));f=max(1.6,.3965*math.sqrt(t))
  for e in spec.margin_legs:
   m=(b-e.threshold)if e.relation=="GT"else(e.threshold-b)
   if m<j:continue
   if abs(b)<=8.5:
    c=(e.relation=="GT"and b>=6.)or(e.relation=="LT"and b<=-6.)
    if not c:continue
   d=m-3.
   if d<=.0 or(d*d)<1.15*t:continue
   g=d/f;k=.5*(1.+math.erf(g/math.sqrt(2.)));l=.5+math.atan(g)/math.pi;i=round(min(.997,.98*k+.02*l),4)
   if i>=.993:h.append({"leg":e,"mode":"LIVE_Q4_ENDGAME_LOCK","p_lock":i,"cushion_pts":round(m,1),"z_endgame":round(g,2),"clock_sec":round(t,1),"period":game.period,"score_str":f"P{game.period} {t:.0f}s {spec.team_a} {score_a}-{score_b} {spec.team_b}"})
 return h
# ======================================================================================
# [13/16] MODULE: src/polymarket_research/riskless_frontier_v2_engine.py
# PURPOSE: Riskless Frontier v2 Engine (NR2 Subset Convert + Free Tail, SP4 NBA Props, BOND2 Whitelisted MOOv2, SOC1 3-Way Soccer, LP1 Implication Matrix, API1 BO3 Esports)
# ======================================================================================

Z0=isinstance;Z6=ValueError
import itertools;import json;import math;import os;import re;import unicodedata;import urllib.request;from dataclasses import dataclass,field;from typing import Any,Dict,List,Mapping,Optional,Tuple;from src.polymarket_research.tradfi_sports_zero_fee_engine import(NegRiskConvertSlateSpec,_extract_market_fee_rate,_net_unit_ask,_norm_team,_parse_clob_tokens,_parse_iso_ts,_walk_side_exact_shares);from src.polymarket_research.uma_nba_endgame_engine import(DEFAULT_POLYGON_RPC,LiveNbaGameState,_canon_nba_team,_parse_json_list,_rpc_post,verify_uma_onchain_proposal_sync);NEGRISK_ADAPTER_ADDR="0xd91e80cf2e7be2e162c6513ced06f1dd0da35296";SEL_NR_GET_QUESTION_COUNT="b7f75d2c";SEL_NR_GET_FEE_BIPS="2582cb5e";SEL_NR_GET_DETERMINED="7ae2e67b";UMA_V4_ADAPTERS=frozenset({"0x65070be91477460d8a7aeeb94ef92fe056c2f2a7","0x69c47de9d4d3dad79590d61b9e05918e03775f24"});MOOV2_ORACLE_ADDR="0x2c0367a9db231ddebd88a94b4f6461a6e47c58b1";UMA_PROPOSER_WHITELIST_ADDR="0x9f35885ce8f67a942d7b2f4fbf937987da08c463";SEL_IS_ON_WHITELIST="3a3ab672";ESPN_NBA_SUMMARY_URL="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={game_id}";BOP_2026_SLUGS=("balance-of-power-2026-midterms","which-party-will-win-the-senate-in-2026","which-party-will-win-the-house-in-2026");_NR_ADAPTER_CACHE={};_WHITELIST_CACHE={};_PLAYER_SUFFIX_RE=re.compile(r"\b(?:jr|sr|ii|iii|iv|v)\b\.?",re.IGNORECASE);_PROP_TITLE_RE=re.compile(r"^(.+?):\s*(Points|Rebounds|Assists|3-Pointers Made|Threes|Three Pointers)\s+O/U\s+(\d+\.5)\b",re.IGNORECASE);_NBA_EM_BAND_RE=re.compile(r"Exact\s+Margin:\s*(.+?)\s+by\s+(\d+)(?:-(\d+)|\+)",re.IGNORECASE);_SOC_ADVANCE_VETO_RE=re.compile(r"\b(?:advance|qualify|lift\s+the\s+trophy|win\s+the\s+(?:cup|final|tie|trophy)|extra\s+time\s+included|penalt(?:y|ies)\s+included)\b",re.IGNORECASE);_SPREAD_PARSE_RE=re.compile(r"^(.+?)\s*\(([+-]?\d+\.5)\)\s*$");_MAP_HC_PAIR_RE=re.compile(r"Map\s+Handicap:\s*(.+?)\s*\(([+-]\d+\.5)\)\s*vs\.?\s*(.+?)\s*\(([+-]\d+\.5)\)",re.IGNORECASE)
def _net_unit_bid(px,fee_rate,fee_exp=1.):p=max(.0,min(1.,float(px)));a=float(fee_rate)*((p*(1.-p))**float(fee_exp))if fee_rate>.0 else.0;return max(.0,p-a)
def _is_half_hook(line):
 if line is None or not math.isfinite(line):return False
 a=abs(float(line))-math.floor(abs(float(line)));return abs(a-.5)<1e-6
def canon_player_name(raw):s=unicodedata.normalize("NFKD",str(raw or"")).encode("ascii","ignore").decode("ascii").lower();s=re.sub(r"[^a-z0-9\s]"," ",s);s=_PLAYER_SUFFIX_RE.sub(" ",s);return re.sub(r"\s+"," ",s).strip()
def verify_negrisk_adapter_slate_sync(neg_risk_market_id,expected_n,rpc_url=None,timeout=4.5):
 b=str(neg_risk_market_id or"").strip().lower()
 if len(b)!=66 or not b.startswith("0x"):return False,0,"INVALID_MARKET_ID"
 e=_NR_ADAPTER_CACHE.get(b)
 if e is not None:
  c,a,f=e
  if f:return False,a,"ALREADY_DETERMINED"
  if c!=expected_n:return False,a,f"QCOUNT_MISMATCH({c}!={expected_n})"
  return True,a,"OK"
 l=rpc_url or os.getenv("POLYGON_RPC_URL")or DEFAULT_POLYGON_RPC;h=b[2:];g=[{"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":NEGRISK_ADAPTER_ADDR,"data":f"0x{SEL_NR_GET_QUESTION_COUNT}{h}"},"latest"]},{"jsonrpc":"2.0","id":2,"method":"eth_call","params":[{"to":NEGRISK_ADAPTER_ADDR,"data":f"0x{SEL_NR_GET_FEE_BIPS}{h}"},"latest"]},{"jsonrpc":"2.0","id":3,"method":"eth_call","params":[{"to":NEGRISK_ADAPTER_ADDR,"data":f"0x{SEL_NR_GET_DETERMINED}{h}"},"latest"]}]
 try:
  j=_rpc_post(l,g,timeout=timeout);d={int(r["id"]):str(r.get("result")or"")for r in j if Z0(r,dict)and"id"in r}
  if not all(d.get(i,"").startswith("0x")and len(d[i])>=66 for i in(1,2,3)):return False,0,"BAD_ADAPTER_RPC"
  c=int(d[1],16);a=int(d[2],16);f=int(d[3],16)!=0
  if not f:_NR_ADAPTER_CACHE[b]=(c,a,f)
  if f:return False,a,"ALREADY_DETERMINED"
  if c!=expected_n:return False,a,f"QCOUNT_MISMATCH({c}!={expected_n})"
  return True,a,"OK"
 except Exception as k:return False,0,f"RPC_ERR:{type(k).__name__}"
def detect_nr2_convert_no_subset_arbs(spec,books_by_token,target_budget_usd=120.,min_edge_pure_cash=.012,min_edge_with_yes_sell=.015,min_shares=6,fee_bips=0):
 if not spec.is_closed_convert_safe:return[]
 A=len(spec.brackets)
 if A<3 or fee_bips<0 or fee_bips>=500:return[]
 g=1.-float(fee_bips)/1e4;a=[]
 for ad,b in enumerate(spec.brackets):Y=books_by_token.get(b["yes_token"])or{};X=books_by_token.get(b["no_token"])or{};v=sorted([(float(x["price"]),float(x["size"]))for x in(X.get("asks")or[])if float(x.get("price",0))>0 and float(x.get("size",0))>0],key=lambda t:t[0]);y=sorted([(float(x["price"]),float(x["size"]))for x in(Y.get("bids")or[])if float(x.get("price",0))>0 and float(x.get("size",0))>0],key=lambda t:-t[0]);fr,fe=float(b["fee_rate"]),float(b["fee_exponent"]);M=_net_unit_ask(v[0][0],fr,fe)if v else 9.9;Q=v[0][1]if v else.0;I=_net_unit_bid(y[0][0],fr,fe)if y else.0;N=y[0][1]if y else.0;a.append({"idx":ad,"bracket":b,"asks_n":v,"bids_y":y,"a_no_net":M,"a_no_sh":Q,"b_yes_net":I,"b_yes_sh":N})
 D=sorted([x for x in a if x["a_no_sh"]>=min_shares and x["a_no_net"]<.995],key=lambda x:x["a_no_net"])[:6];k=[]
 for S in(2,3):
  if len(D)>=S and S<=A-1:
   for Z in itertools.combinations([x["idx"]for x in D],S):k.append(tuple(sorted(Z)))
 if all(x["a_no_sh"]>=min_shares and x["a_no_net"]<.998 for x in a):k.append(tuple(range(A)))
 R=[];L=set()
 for m in k:
  if m in L:continue
  L.add(m);K=len(m);W=set(m);G=[i for i in range(A)if i not in W];q=sum(a[i]["a_no_net"]for i in m)
  if q<=.0:continue
  J=min(a[i]["a_no_sh"]for i in m);F=int(math.floor(min(J,target_budget_usd/max(.25,q))))
  if F<min_shares:continue
  p=sorted([i for i in G if a[i]["b_yes_net"]>=.004 and a[i]["b_yes_sh"]>=min_shares*g],key=lambda i:-a[i]["b_yes_net"]);e=None
  for V in range(0,len(p)+1):
   z=sorted(p[:V]);T=sorted([i for i in G if i not in set(z)]);n=F
   if z:O=min(a[j]["b_yes_sh"]/max(g,1e-6)for j in z);n=int(math.floor(min(float(F),O)))
   if n<min_shares:continue
   f=[];ok=True
   for i in m:
    bi=a[i]["bracket"];wi=_walk_side_exact_shares((books_by_token.get(bi["no_token"])or{}).get("asks")or[],float(n),float(bi["fee_rate"]),float(bi["fee_exponent"]),is_ask=True)
    if wi is None:ok=False;break
    f.append((bi,wi))
   if not ok:continue
   s=float(n)*g;c=[]
   for j in z:
    bj=a[j]["bracket"];wj=_walk_side_exact_shares((books_by_token.get(bj["yes_token"])or{}).get("bids")or[],s,float(bj["fee_rate"]),float(bj["fee_exponent"]),is_ask=False)
    if wj is None or wj["net_per_share"]<=.002:ok=False;break
    c.append((bj,wj))
   if not ok:continue
   B=sum(w["net_per_share"]for _,w in f);h=float(K-1)*g;C=g*sum(w["net_per_share"]for _,w in c);r=h+C;E=round(r-B,5);P=min_edge_pure_cash if not z else min_edge_with_yes_sell
   if E<P:continue
   o=[int(a[i]["bracket"]["question_index"])for i in m];l=sum(1<<qi for qi in o);H=min([w["l1_usd"]for _,w in f]+([w["l1_usd"]for _,w in c]if c else[9999.]));d=[a[u]["bracket"]for u in T];U={"mode":"NR2_SUBSET_CONVERT_FREE_TAIL"if d else"NR2_PURE_CASH_CONVERT","event_id":spec.event_id,"slug":spec.slug,"title":spec.title,"neg_risk_market_id":spec.neg_risk_market_id,"m_no_legs":K,"n_total":A,"question_indices":o,"no_question_indices":o,"index_set":l,"index_set_int":l,"shares":n,"converted_shares_out":round(s,4),"fee_bips":fee_bips,"no_cost_per_share":round(B,4),"usdc_converted_per_share":round(h,4),"yes_bid_proceeds_per_share":round(C,4),"net_proceeds_per_share":round(r,4),"net_edge_per_share":round(E,4),"total_cost_usd":round(sum(w["net_cash_usd"]for _,w in f),2),"total_net_profit_usd":round(n*E,2),"total_fee_usd":round(sum(w["fee_usd"]for _,w in f)+sum(w["fee_usd"]for _,w in c),4),"l1_usd":round(H,2),"no_legs":[{"token_id":b["no_token"],"bracket":b,"walk":w}for b,w in f],"yes_sell_legs":[{"token_id":b["yes_token"],"bracket":b,"walk":w}for b,w in c],"retained_free_yes_brackets":d,"retained_tail_count":len(d),"close_ts":spec.end_ts,"label":(f"NR2({K}/{A}NO->${h:.2f}+SELL[{len(c)}Y]+FREE_TAIL[{len(d)}Y])")}
   if e is None or U["net_edge_per_share"]>e["net_edge_per_share"]:e=U
  if e is not None:R.append(e)
 R.sort(key=lambda x:(-float(x["net_edge_per_share"]),-int(x["retained_tail_count"])));return R
@dataclass
class NbaPlayerPropRung:event_id:str;event_slug:str;game_title:str;market_id:str;condition_id:str;player_name:str;player_key:str;stat_type:str;line:float;yes_token:str;no_token:str;fee_rate:float;tipoff_ts:float;settle_est_ts:float;home_team:str;away_team:str;fee_exponent:float=1.
@dataclass
class NbaPlayerPropSlate:event_id:str;slug:str;title:str;tipoff_ts:float;settle_est_ts:float;home_team:str;away_team:str;props_by_player_stat:Dict[Tuple[str,str],List[NbaPlayerPropRung]]=field(default_factory=dict)
_ALLOWED_NBA_PROP_SMTS=frozenset({"points","rebounds","assists","threes"})
def parse_nba_player_props_from_event(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived"):return None
 l=str(ev.get("slug")or"").lower()
 if not l.startswith("nba-")or l.endswith("-exact-margin"):return None
 h=str(ev.get("title")or"");g=re.split(r"\s+(?:vs\.?|@)\s+",h,maxsplit=1,flags=re.IGNORECASE)
 if len(g)!=2:return None
 i,j=_canon_nba_team(g[0]),_canon_nba_team(g[1]);b=_parse_iso_ts(ev.get("startTime")or ev.get("gameStartTime")or ev.get("endDate"))or.0
 if b<=.0:return None
 if now_ts is not None and b<now_ts-8.*3600.:return None
 d=b+3.25*3600.;n=str(ev.get("id")or"");a={}
 for m in ev.get("markets")or[]:
  if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
  u=str(m.get("sportsMarketType")or"").strip().lower()
  if u not in _ALLOWED_NBA_PROP_SMTS:continue
  y,x=_extract_market_fee_rate(m);s=_parse_clob_tokens(m);v=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
  if not s or v!=["yes","no"]:continue
  e=m.get("line")
  try:f=float(e)if e is not None else float("nan")
  except(TypeError,Z6):f=float("nan")
  t=str(m.get("groupItemTitle")or m.get("question")or"").strip();p=_PROP_TITLE_RE.match(t)
  if not p:continue
  c=p.group(1).strip()
  if not math.isfinite(f):f=float(p.group(3))
  if not _is_half_hook(f)or f<.5:continue
  q=canon_player_name(c)
  if not q:continue
  w=NbaPlayerPropRung(event_id=n,event_slug=l,game_title=h,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),player_name=c,player_key=q,stat_type=u,line=f,yes_token=s[0],no_token=s[1],fee_rate=y,tipoff_ts=b,settle_est_ts=d,home_team=j,away_team=i,fee_exponent=x);a.setdefault((q,u),[]).append(w)
 if not a:return None
 for k in a:a[k].sort(key=lambda r:r.line)
 return NbaPlayerPropSlate(event_id=n,slug=l,title=h,tipoff_ts=b,settle_est_ts=d,home_team=j,away_team=i,props_by_player_stat=a)
def detect_sp4_milestone_ladder_boxes(slate,best_asks,max_box_cost_net=.992):
 h=[]
 for(_,e),f in slate.props_by_player_stat.items():
  if len(f)<2:continue
  for i in range(len(f)):
   b=f[i];c=best_asks.get(b.yes_token)
   if c is None or not(.02<=c<=.98):continue
   for j in range(i+1,len(f)):
    d=f[j]
    if d.line<=b.line+.1:continue
    a=best_asks.get(d.no_token)
    if a is None or not(.02<=a<=.98):continue
    g=round(float(c)+float(a),4);k=round(_net_unit_ask(float(c),b.fee_rate,b.fee_exponent)+_net_unit_ask(float(a),d.fee_rate,d.fee_exponent),4)
    if k<=max_box_cost_net:h.append({"mode":"SP4_MILESTONE_POLISH_MIDDLE","event_id":slate.event_id,"slug":slate.slug,"title":slate.title,"player_name":b.player_name,"stat_type":e,"line_low":b.line,"line_high":d.line,"box_cost_gross":g,"box_cost_net":k,"close_ts":slate.settle_est_ts,"leg_a":{"token_id":b.yes_token,"opp_token_id":b.no_token,"condition_id":b.condition_id,"market_id":b.market_id,"side":"YES","label":f"{b.player_name} {e.upper()} O{b.line}","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"strike":b.line},"leg_b":{"token_id":d.no_token,"opp_token_id":d.yes_token,"condition_id":d.condition_id,"market_id":d.market_id,"side":"NO","label":f"{d.player_name} {e.upper()} U{d.line}","fee_rate":d.fee_rate,"fee_exponent":d.fee_exponent,"neg_risk":False,"strike":d.line},"label":f"{b.player_name} {e} O{b.line} + U{d.line}"})
 h.sort(key=lambda x:(float(x["box_cost_net"]),-(float(x["line_high"])-float(x["line_low"]))));return h
def parse_espn_nba_boxscore_players(summary_json):
 q={}
 for j in((summary_json or{}).get("boxscore")or{}).get("players")or[]:
  for c in j.get("statistics")or[]:
   d=[str(k)for k in(c.get("keys")or[])]
   if not d:continue
   b=next((i for i,k in enumerate(d)if k=="minutes"),-1);g=next((i for i,k in enumerate(d)if k=="points"),-1);h=next((i for i,k in enumerate(d)if k=="rebounds"),-1);f=next((i for i,k in enumerate(d)if k=="assists"),-1);e=next((i for i,k in enumerate(d)if k.startswith("threePointFieldGoalsMade")),-1)
   for o in c.get("athletes")or[]:
    if o.get("didNotPlay"):continue
    p=str((o.get("athlete")or{}).get("displayName")or"");m=canon_player_name(p);a=o.get("stats")or[]
    if not m or not a:continue
    if b>=0 and b<len(a):
     n=str(a[b]).strip()
     if n in("","0","0:00","--"):continue
    l={}
    try:
     if 0<=g<len(a):l["points"]=int(str(a[g]).split("-")[0])
     if 0<=h<len(a):l["rebounds"]=int(str(a[h]).split("-")[0])
     if 0<=f<len(a):l["assists"]=int(str(a[f]).split("-")[0])
     if 0<=e<len(a):l["threes"]=int(str(a[e]).split("-")[0])
    except Z6:continue
    if l:q[m]=l
 return q
def parse_espn_nba_play_scoring_players(summary_json):
 a={}
 for e in((summary_json or{}).get("boxscore")or{}).get("players")or[]:
  for d in e.get("statistics")or[]:
   for i in d.get("athletes")or[]:
    f=str((i.get("athlete")or{}).get("id")or"").strip();g=str((i.get("athlete")or{}).get("displayName")or"").strip()
    if f and g:a[f]=canon_player_name(g)
 c=(summary_json or{}).get("plays")or[]
 if not Z0(c,list)or not c or not a:return{}
 j={}
 for l in c:
  if not Z0(l,Mapping)or not l.get("scoringPlay"):continue
  m=int(l.get("scoreValue")or 0)
  if m<=0 or m>4:continue
  b=l.get("participants")or[]
  if not b or not Z0(b[0],Mapping):continue
  f=str((b[0].get("athlete")or{}).get("id")or"").strip();h=a.get(f)
  if not h:continue
  k=j.setdefault(h,{"points":0,"threes":0});k["points"]+=m
  if m==3:k["threes"]+=1
 return j
def fetch_espn_nba_boxscore_players_sync(espn_game_id,timeout=5.):c=ESPN_NBA_SUMMARY_URL.format(game_id=espn_game_id);b=urllib.request.Request(c,headers={"User-Agent":"DominusSportsOracle/1.0"});a=json.loads(urllib.request.urlopen(b,timeout=timeout).read().decode("utf-8"));return parse_espn_nba_boxscore_players(a)
def evaluate_sp4_ingame_clinch_locks(slate,game_state,player_stats,*,play_stats=None):
 if game_state.state not in("in","post")or not player_stats:return[]
 b=bool(game_state.completed and game_state.state=="post");h=[]
 for(i,c),j in slate.props_by_player_stat.items():
  f=player_stats.get(i)
  if not f or c not in f:continue
  a=int(f[c])
  if not b and play_stats and c in("points","threes")and i in play_stats:a=min(a,int(play_stats[i].get(c,0)))
  d=1 if(b and c in("points","threes"))else 2
  for r in j:
   g=int(math.floor(r.line))+d
   if a>=g:e=round(float(a)-r.line,1);k=.999 if(b or e>=2.5)else.996;h.append({"mode":"SP4_FINAL_STAT_LOCK"if b else"SP4_LIVE_STAT_CLINCH","rung":r,"current_stat":a,"cushion":e,"p_lock":k,"game_state":game_state.state,"period":game_state.period})
 return h
def verify_proposer_whitelisted_sync(proposer_addr,rpc_url=None,timeout=4.5):
 a=str(proposer_addr or"").strip().lower()
 if len(a)!=42 or not a.startswith("0x"):return False
 if a in _WHITELIST_CACHE:return _WHITELIST_CACHE[a]
 f=rpc_url or os.getenv("POLYGON_RPC_URL")or DEFAULT_POLYGON_RPC;c=f"0x{SEL_IS_ON_WHITELIST}{a[2:].rjust(64,'0')}"
 try:e=_rpc_post(f,{"jsonrpc":"2.0","id":1,"method":"eth_call","params":[{"to":UMA_PROPOSER_WHITELIST_ADDR,"data":c},"latest"]},timeout=timeout);b=str((e or{}).get("result")or"");d=b.startswith("0x")and len(b)>=66 and(int(b,16)==1);_WHITELIST_CACHE[a]=d;return d
 except Exception:return False
def verify_bond2_moov2_final_hour_sync(m,rpc_url=None,now_ts=None,min_proposal_age_sec=3600.,min_rem_challenge_sec=180.,max_rem_challenge_sec=3300.):
 a=verify_uma_onchain_proposal_sync(m,rpc_url=rpc_url,now_ts=now_ts,min_proposal_age_sec=min_proposal_age_sec,max_rem_challenge_sec=max_rem_challenge_sec)
 if not a.get("verified"):return a
 if str(a.get("adapter")or"").lower()not in UMA_V4_ADAPTERS:return{"verified":False,"reason":"NOT_V4_ADAPTER"}
 if str(a.get("oo_address")or"").lower()!=MOOV2_ORACLE_ADDR:return{"verified":False,"reason":"NOT_MOOV2_ORACLE"}
 b=float(a.get("rem_challenge_sec")or.0)
 if b<min_rem_challenge_sec:return{"verified":False,"reason":f"REM_TOO_SHORT({b:.0f}s)"}
 if not verify_proposer_whitelisted_sync(str(a.get("proposer")or""),rpc_url=rpc_url):return{"verified":False,"reason":"PROPOSER_NOT_WHITELISTED"}
 c=dict(a);c["proposer_whitelisted"]=True;c["moov2_final_hour"]=True;return c
@dataclass
class SoccerRegulationTree:game_id:str;event_id_3way:str;slug_3way:str;title:str;neg_risk_market_id:str;end_ts:float;home_team:str;away_team:str;home_leg:Dict[str,Any];draw_leg:Dict[str,Any];away_leg:Dict[str,Any];over05_leg:Optional[Dict[str,Any]]=None;totals:List[Dict[str,Any]]=field(default_factory=list);spreads:List[Dict[str,Any]]=field(default_factory=list)
def link_and_parse_soccer_regulation_trees(events,now_ts=None):
 D={}
 for ev in events or[]:
  if not Z0(ev,dict)or ev.get("closed")or ev.get("archived"):continue
  R=str(ev.get("gameId")or"").strip()
  if R:D.setdefault(R,[]).append(ev)
 N={}
 for R,I in D.items():
  a=None;h=None
  for e in I:
   sl=str(e.get("slug")or"").lower();V=e.get("markets")or[]
   if sl.endswith("-more-markets")and not e.get("negRisk"):h=e
   elif(bool(e.get("negRisk"))and not bool(e.get("negRiskAugmented",True))and len(V)==3 and not any(sl.endswith(suf)for suf in("-halftime-result","-second-half-result","-first-to-score","-exact-score"))and all(str(m.get("sportsMarketType")or"").lower()in("moneyline","soccer_match_winner","")for m in V)):a=e
  if a is None:continue
  s=_parse_iso_ts(a.get("startTime")or a.get("endDate"))or.0
  if s<=.0 or(now_ts is not None and s<now_ts-4.*3600.):continue
  z=str(a.get("negRiskMarketID")or"").strip().lower();t=None;r=None;q=None;f=[];c=False
  for Y,m in enumerate(a.get("markets")or[]):
   if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:c=True;break
   C=str(m.get("question")or"");aa=str(m.get("description")or"");S=str(m.get("groupItemTitle")or"").strip()
   if _SOC_ADVANCE_VETO_RE.search(f"{C}\n{aa}\n{S}"):c=True;break
   Q=_parse_clob_tokens(m);ac=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
   if not Q or ac!=["yes","no"]:c=True;break
   fr,ab=_extract_market_fee_rate(m);P=str(m.get("questionID")or"").strip().lower();Z=int(P[64:],16)if(len(P)==66 and P.startswith("0x"))else Y;K={"market_id":str(m.get("id")or""),"condition_id":str(m.get("conditionId")or""),"question_index":Z,"label":S or C[:36],"team_norm":_norm_team(S),"yes_token":Q[0],"no_token":Q[1],"fee_rate":fr,"fee_exponent":ab,"neg_risk":True}
   if"draw"in S.lower()or"end in a draw"in C.lower():r=K
   else:f.append(K)
  if c or r is None or len(f)!=2:continue
  t,q=f[0],f[1];n=SoccerRegulationTree(game_id=R,event_id_3way=str(a.get("id")or""),slug_3way=str(a.get("slug")or""),title=str(a.get("title")or a.get("slug")or""),neg_risk_market_id=z,end_ts=s+2.5*3600.,home_team=t["team_norm"],away_team=q["team_norm"],home_leg=t,draw_leg=r,away_leg=q)
  if h is not None:
   j={str(m3.get("fallbackResolutionType")or"").strip().lower()for m3 in(a.get("markets")or[])if Z0(m3,Mapping)};p=any(bool(re.search(r"incomplete\s+(?:first|1st)\s+half[^.]{0,120}(?:50[\s/\-]*50|0\.50)",str(m3.get("description")or""),re.IGNORECASE))for m3 in(a.get("markets")or[])if Z0(m3,Mapping))
   for w in h.get("markets")or[]:
    if w.get("closed")or w.get("archived")or w.get("acceptingOrders")is False:continue
    u=str(w.get("description")or"");ad=str(w.get("question")or"");E=str(w.get("groupItemTitle")or"").strip()
    if _SOC_ADVANCE_VETO_RE.search(f"{ad}\n{u}\n{E}"):continue
    X=str(w.get("fallbackResolutionType")or"").strip().lower();l=j|{X};B={v for v in l if v}
    if len(B)>1 or(B and""in l and any(k in B for k in("none","equal_split"))):continue
    y=bool(re.search(r"incomplete\s+(?:first|1st)\s+half[^.]{0,120}(?:50[\s/\-]*50|0\.50)",u,re.IGNORECASE))
    if y!=p:continue
    b=_parse_clob_tokens(w);d=[str(o).strip()for o in _parse_json_list(w.get("outcomes"))]
    if not b or len(d)!=2:continue
    U,T=_extract_market_fee_rate(w);L=str(w.get("sportsMarketType")or"").strip().lower()
    try:i=float(w.get("line"))if w.get("line")is not None else float("nan")
    except(TypeError,Z6):i=float("nan")
    if L=="totals"and _is_half_hook(i):
     o0=d[0].lower();F,A=(b[0],b[1])if"over"in o0 else(b[1],b[0]);M={"market_id":str(w.get("id")or""),"condition_id":str(w.get("conditionId")or""),"line":abs(i),"over_token":F,"under_token":A,"fee_rate":U,"fee_exponent":T,"neg_risk":False};n.totals.append(M)
     if abs(abs(i)-.5)<1e-6:n.over05_leg=M
    elif L=="spreads"and _is_half_hook(i)and i<0:
     O=_SPREAD_PARSE_RE.match(E)
     if O:g=_norm_team(O.group(1));W=_norm_team(d[0]);J,H=(b[0],b[1])if g==W else(b[1],b[0]);G=d[1]if g==W else d[0];n.spreads.append({"market_id":str(w.get("id")or""),"condition_id":str(w.get("conditionId")or""),"fav_team":g,"fav_label":O.group(1).strip(),"dog_label":G,"abs_line":abs(i),"fav_minus_token":J,"dog_plus_token":H,"fee_rate":U,"fee_exponent":T,"neg_risk":False})
   n.totals.sort(key=lambda x:float(x["line"]));n.spreads.sort(key=lambda x:(x["fav_team"],float(x["abs_line"])))
  N[R]=n
 return N
def detect_soc1_regulation_boxes(tree,books_by_token,best_asks,max_2leg_cost_net=.988,min_conv_edge_ps=.01,target_budget_usd=120.):
 c=[];d=[]
 if tree.over05_leg is not None:
  E,p=tree.draw_leg,tree.over05_leg;H=best_asks.get(E["yes_token"]);I=best_asks.get(p["over_token"])
  if H is not None and I is not None:
   g=round(_net_unit_ask(H,E["fee_rate"],E["fee_exponent"])+_net_unit_ask(I,p["fee_rate"],p["fee_exponent"]),4)
   if g<=max_2leg_cost_net:c.append({"mode":"SOC1_SCORING_DRAW_CORRIDOR","game_id":tree.game_id,"title":tree.title,"box_cost_net":g,"close_ts":tree.end_ts,"leg_a":{"token_id":E["yes_token"],"opp_token_id":E["no_token"],"condition_id":E["condition_id"],"market_id":E["market_id"],"side":"YES","label":"YES[Draw]","fee_rate":E["fee_rate"],"fee_exponent":E["fee_exponent"],"neg_risk":True,"strike":.5},"leg_b":{"token_id":p["over_token"],"opp_token_id":p["under_token"],"condition_id":p["condition_id"],"market_id":p["market_id"],"side":"OVER","label":"OVER[0.5 Goals]","fee_rate":p["fee_rate"],"fee_exponent":p["fee_exponent"],"neg_risk":False,"strike":.5},"label":f"{tree.title}: YES[Draw] + OVER[0.5 Goals]"})
 for i in range(len(tree.totals)):
  f=tree.totals[i];D=best_asks.get(f["over_token"])
  if D is None:continue
  for j in range(i+1,len(tree.totals)):
   e=tree.totals[j]
   if e["line"]<=f["line"]+.1:continue
   C=best_asks.get(e["under_token"])
   if C is None:continue
   g=round(_net_unit_ask(D,f["fee_rate"],f["fee_exponent"])+_net_unit_ask(C,e["fee_rate"],e["fee_exponent"]),4)
   if g<=max_2leg_cost_net:c.append({"mode":"SOC1_GOAL_CORRIDOR_BOX","game_id":tree.game_id,"title":tree.title,"box_cost_net":g,"close_ts":tree.end_ts,"leg_a":{"token_id":f["over_token"],"opp_token_id":f["under_token"],"condition_id":f["condition_id"],"market_id":f["market_id"],"side":"OVER","label":f"O{f['line']}","fee_rate":f["fee_rate"],"fee_exponent":f["fee_exponent"],"neg_risk":False,"strike":f["line"]},"leg_b":{"token_id":e["under_token"],"opp_token_id":e["over_token"],"condition_id":e["condition_id"],"market_id":e["market_id"],"side":"UNDER","label":f"U{e['line']}","fee_rate":e["fee_rate"],"fee_exponent":e["fee_exponent"],"neg_risk":False,"strike":e["line"]},"label":f"{tree.title}: Goals O{f['line']} + U{e['line']}"})
 for i in range(len(tree.spreads)):
  r=tree.spreads[i];F=best_asks.get(r["fav_minus_token"])
  if F is None:continue
  for j in range(i+1,len(tree.spreads)):
   s=tree.spreads[j]
   if s["fav_team"]!=r["fav_team"]or s["abs_line"]<=r["abs_line"]+.1:continue
   G=best_asks.get(s["dog_plus_token"])
   if G is None:continue
   g=round(_net_unit_ask(F,r["fee_rate"],r["fee_exponent"])+_net_unit_ask(G,s["fee_rate"],s["fee_exponent"]),4)
   if g<=max_2leg_cost_net:c.append({"mode":"SOC1_HANDICAP_CORRIDOR_BOX","game_id":tree.game_id,"title":tree.title,"box_cost_net":g,"close_ts":tree.end_ts,"leg_a":{"token_id":r["fav_minus_token"],"opp_token_id":r["dog_plus_token"],"condition_id":r["condition_id"],"market_id":r["market_id"],"side":"SPREAD","label":f"{r['fav_label']}(-{r['abs_line']})","fee_rate":r["fee_rate"],"fee_exponent":r["fee_exponent"],"neg_risk":False,"strike":-r["abs_line"]},"leg_b":{"token_id":s["dog_plus_token"],"opp_token_id":s["fav_minus_token"],"condition_id":s["condition_id"],"market_id":s["market_id"],"side":"SPREAD","label":f"{s['dog_label']}(+{s['abs_line']})","fee_rate":s["fee_rate"],"fee_exponent":s["fee_exponent"],"neg_risk":False,"strike":s["abs_line"]},"label":f"{tree.title}: {r['fav_label']}(-{r['abs_line']}) + {s['dog_label']}(+{s['abs_line']})"})
 t=[tree.home_leg,tree.draw_leg,tree.away_leg]
 if len(tree.neg_risk_market_id)==66 and{int(x["question_index"])for x in t}=={0,1,2}:
  for B in range(3):
   z=t[B];v,w=[t[u]for u in range(3)if u!=B];J=books_by_token.get(v["no_token"])or{};K=books_by_token.get(w["no_token"])or{};L=books_by_token.get(z["yes_token"])or{};m=J.get("asks")or[];n=K.get("asks")or[];o=L.get("bids")or[]
   if not(m and n and o):continue
   M=min(max((float(a.get("size",0))for a in m[:1]),default=.0),max((float(a.get("size",0))for a in n[:1]),default=.0),max((float(b.get("size",0))for b in o[:1]),default=.0));h=int(math.floor(min(M,target_budget_usd/.8)))
   if h<6:continue
   O=_walk_side_exact_shares(m,float(h),v["fee_rate"],v["fee_exponent"],is_ask=True);P=_walk_side_exact_shares(n,float(h),w["fee_rate"],w["fee_exponent"],is_ask=True);N=_walk_side_exact_shares(o,float(h),z["fee_rate"],z["fee_exponent"],is_ask=False)
   if O is None or P is None or N is None:continue
   k=O["net_per_share"]+P["net_per_share"];A=1.+N["net_per_share"];l=round(A-k,5)
   if l>=min_conv_edge_ps:y=sorted([int(v["question_index"]),int(w["question_index"])]);d.append({"mode":"SOC1_3WAY_CONVERT_SYNTHETIC","event_id":tree.event_id_3way,"game_id":tree.game_id,"title":tree.title,"neg_risk_market_id":tree.neg_risk_market_id,"m_no_legs":2,"n_total":3,"no_question_indices":y,"index_set_int":sum(1<<q for q in y),"shares":h,"no_cost_per_share":round(k,4),"yes_bid_proceeds_per_share":round(N["net_per_share"],4),"net_edge_per_share":round(l,4),"total_net_profit_usd":round(h*l,2),"l1_usd":round(min(O["l1_usd"],P["l1_usd"],N["l1_usd"]),2),"no_legs":[{"token_id":v["no_token"],"bracket":v,"walk":O},{"token_id":w["no_token"],"bracket":w,"walk":P}],"yes_sell_legs":[{"token_id":z["yes_token"],"bracket":z,"walk":N}],"close_ts":tree.end_ts,"label":f"SOC1_CONV(NO[{v['label'][:12]}]+NO[{w['label'][:12]}]->$1+SELL[{z['label'][:12]}])"})
 c.sort(key=lambda x:float(x["box_cost_net"]));d.sort(key=lambda x:-float(x["net_edge_per_share"]));return{"two_leg_boxes":c,"convert_arbs":d}
def find_state_matrix_dominance_boxes(legs,best_asks,max_2leg_cost_net=.994,max_3leg_cost_net=.992):
 a=[]
 for w in legs:
  o=str(w["token_id"])
  if o not in best_asks:continue
  y=float(best_asks[o])
  if not(.001<=y<=.992):continue
  n=_net_unit_ask(y,float(w.get("fee_rate",.0)),float(w.get("fee_exponent",1.)));a.append((w,y,n))
 if len(a)<2:return[]
 b=len(a[0][0]["payoff_vec"]);e=[]
 for i in range(len(a)):
  l,_,t=a[i];q=l["payoff_vec"]
  for j in range(i+1,len(a)):
   m,_,u=a[j]
   if l["market_id"]==m["market_id"]:continue
   g=round(t+u,4)
   if g>max_2leg_cost_net:continue
   r=m["payoff_vec"];f=[q[s]+r[s]for s in range(b)]
   if min(f)>=1.-1e-9:e.append({"n_legs":2,"box_cost_net":g,"min_payout":round(min(f),4),"max_payout":round(max(f),4),"jackpot_states":sum(1 for v in f if v>=1.5-1e-9),"legs":[l,m],"close_ts":max(float(l["end_ts"]),float(m["end_ts"])),"label":f"{l['label']} + {m['label']}"})
 c=sorted(a,key=lambda x:x[2])[:18]
 for i in range(len(c)):
  l,_,t=c[i];q=l["payoff_vec"]
  for j in range(i+1,len(c)):
   m,_,u=c[j]
   if t+u>max_3leg_cost_net:continue
   r=m["payoff_vec"]
   if min(q[s]+r[s]for s in range(b))>=1.-1e-9:continue
   for k in range(j+1,len(c)):
    p,_,A=c[k];h=round(t+u+A,4)
    if h>max_3leg_cost_net:continue
    if len({l["market_id"],m["market_id"],p["market_id"]})<2:continue
    z=p["payoff_vec"]
    if min(q[s]+z[s]for s in range(b))>=1.-1e-9:continue
    if min(r[s]+z[s]for s in range(b))>=1.-1e-9:continue
    d=[q[s]+r[s]+z[s]for s in range(b)]
    if min(d)>=1.-1e-9:e.append({"n_legs":3,"box_cost_net":h,"min_payout":round(min(d),4),"max_payout":round(max(d),4),"jackpot_states":sum(1 for v in d if v>=1.5-1e-9),"legs":[l,m,p],"close_ts":max(float(l["end_ts"]),float(m["end_ts"]),float(p["end_ts"])),"label":f"{l['label']} + {m['label']} + {p['label']}"})
 e.sort(key=lambda x:(float(x["box_cost_net"]),-int(x["jackpot_states"])));return e
BOP_9_STATES=(("D","D"),("D","R"),("D","O"),("R","D"),("R","R"),("R","O"),("O","D"),("O","R"),("O","O"))
def build_lp1_bop_2026_truth_legs(events_by_slug):
 b=[]
 def a(m,event_slug,tag_lbl,yes_fn):
  if m.get("closed")or m.get("archived")or m.get("active")is False:return
  g=_parse_clob_tokens(m)
  if not g:return
  o,n=_extract_market_fee_rate(m);h=_parse_iso_ts(m.get("endDate"))or.0;l=str(m.get("id")or"");k=str(m.get("conditionId")or"");p=bool(m.get("negRisk"));i=[1. if yes_fn(r,q)else.0 for r,q in BOP_9_STATES];j=[1.-x for x in i];b.append({"event_slug":event_slug,"market_id":l,"condition_id":k,"token_id":g[0],"opp_token_id":g[1],"side":"YES","label":f"YES[{tag_lbl}]","fee_rate":o,"fee_exponent":n,"neg_risk":p,"end_ts":h,"payoff_vec":i,"strike":1.});b.append({"event_slug":event_slug,"market_id":l,"condition_id":k,"token_id":g[1],"opp_token_id":g[0],"side":"NO","label":f"NO[{tag_lbl}]","fee_rate":o,"fee_exponent":n,"neg_risk":p,"end_ts":h,"payoff_vec":j,"strike":1.})
 d=events_by_slug.get("balance-of-power-2026-midterms")or{}
 for m in d.get("markets")or[]:
  q=str(m.get("question")or m.get("groupItemTitle")or"").lower()
  if"d senate, d house"in q or"democrats sweep"in q:a(m,"bop","BOP:D_Sweep",lambda s,h:s=="D"and h=="D")
  elif"d senate, r house"in q:a(m,"bop","BOP:DSen_RHouse",lambda s,h:s=="D"and h=="R")
  elif"r senate, d house"in q:a(m,"bop","BOP:RSen_DHouse",lambda s,h:s=="R"and h=="D")
  elif"r senate, r house"in q or"republicans sweep"in q:a(m,"bop","BOP:R_Sweep",lambda s,h:s=="R"and h=="R")
  elif"other"in q:a(m,"bop","BOP:Other",lambda s,h:s=="O"or h=="O")
 f=events_by_slug.get("which-party-will-win-the-senate-in-2026")or{}
 for m in f.get("markets")or[]:
  c=str(m.get("groupItemTitle")or"").strip().lower()
  if c=="democratic party":a(m,"senate","Sen:Dem",lambda s,h:s=="D")
  elif c=="republican party":a(m,"senate","Sen:Rep",lambda s,h:s=="R")
 e=events_by_slug.get("which-party-will-win-the-house-in-2026")or{}
 for m in e.get("markets")or[]:
  c=str(m.get("groupItemTitle")or"").strip().lower()
  if c=="democratic party":a(m,"house","House:Dem",lambda s,h:h=="D")
  elif c=="republican party":a(m,"house","House:Rep",lambda s,h:h=="R")
 return b
_EM_BANDS=((1,5),(6,10),(11,15),(16,20),(21,999))
def build_lp1_nba_exact_margin_bundle(parent_ev,em_ev):
 if parent_ev.get("closed")or em_ev.get("closed")or not em_ev.get("negRisk")or em_ev.get("negRiskAugmented",True):return None
 A=em_ev.get("markets")or[]
 if len(A)!=11:return None
 d=(_parse_iso_ts(parent_ev.get("startTime")or parent_ev.get("endDate"))or.0)+3.25*3600.;E=str(em_ev.get("negRiskMarketID")or"").strip().lower();e=next((m for m in(parent_ev.get("markets")or[])if str(m.get("sportsMarketType")or"").lower()=="moneyline"and not m.get("closed")),None)
 if e is None:return None
 c=_parse_clob_tokens(e);b=[str(o).strip()for o in _parse_json_list(e.get("outcomes"))];N,M=_extract_market_fee_rate(e)
 if not c or len(b)!=2:return None
 l,n=_canon_nba_team(b[0]),_canon_nba_team(b[1]);H=str(e.get("id")or"");G=str(e.get("conditionId")or"");q=[];ab=[1.]*5+[.0]*5+[.5];ac=[.0]*5+[1.]*5+[.5];q.append({"market_id":H,"condition_id":G,"token_id":c[0],"opp_token_id":c[1],"side":"ML_A","label":f"ML[{b[0]}]","fee_rate":N,"fee_exponent":M,"neg_risk":False,"end_ts":d,"payoff_vec":ab,"strike":.0});q.append({"market_id":H,"condition_id":G,"token_id":c[1],"opp_token_id":c[0],"side":"ML_B","label":f"ML[{b[1]}]","fee_rate":N,"fee_exponent":M,"neg_risk":False,"end_ts":d,"payoff_vec":ac,"strike":.0});j={5.5:1,10.5:2,15.5:3,20.5:4}
 for R in parent_ev.get("markets")or[]:
  if R.get("closed")or str(R.get("sportsMarketType")or"").lower()!="spreads":continue
  V,T=_extract_market_fee_rate(R)
  try:r=abs(float(R.get("line")))
  except(TypeError,Z6):continue
  if r not in j:continue
  D=_parse_clob_tokens(R);I=[str(o).strip()for o in _parse_json_list(R.get("outcomes"))];X=str(R.get("groupItemTitle")or R.get("question")or"");W=re.search(r"([A-Za-z0-9\s\.]+?)\s*\(-"+re.escape(str(r))+r"\)",X)
  if not D or len(I)!=2 or not W:continue
  w=_canon_nba_team(W.group(1));y=j[r];af=_canon_nba_team(I[0]);B,z=(D[0],D[1])if w==af else(D[1],D[0])
  if w==l:F=[1. if idx>=y else.0 for idx in range(5)]+[.0]*5+[.5]
  elif w==n:F=[.0]*5+[1. if idx>=y else.0 for idx in range(5)]+[.5]
  else:continue
  aa=[1.-x if i<10 else.5 for i,x in enumerate(F)];O,J=str(R.get("id")or""),str(R.get("conditionId")or"");q.append({"market_id":O,"condition_id":J,"token_id":B,"opp_token_id":z,"side":"SPREAD","label":f"{w.title()}(-{r})","fee_rate":V,"fee_exponent":T,"neg_risk":False,"end_ts":d,"payoff_vec":F,"strike":-r});q.append({"market_id":O,"condition_id":J,"token_id":z,"opp_token_id":B,"side":"SPREAD","label":f"Opp(+{r})","fee_rate":V,"fee_exponent":T,"neg_risk":False,"end_ts":d,"payoff_vec":aa,"strike":r})
 f=[];g=[];h=set()
 for Y,m in enumerate(A):
  if m.get("closed")or m.get("archived"):return None
  U,S=_extract_market_fee_rate(m);C=_parse_clob_tokens(m)
  if not C:return None
  ad=str(m.get("groupItemTitle")or m.get("question")or"").strip();Q=str(m.get("questionID")or"").strip().lower();Z=int(Q[64:],16)if(len(Q)==66 and Q.startswith("0x"))else Y;a=None
  if"other"in ad.lower():a=10
  else:
   ae=_NBA_EM_BAND_RE.search(ad)
   if ae:
    t=_canon_nba_team(ae.group(1));lo=int(ae.group(2));u=next((k for k,(blo,_)in enumerate(_EM_BANDS)if blo==lo),None)
    if u is not None:
     if t==l or t in l or l in t:a=u
     elif t==n or t in n or n in t:a=5+u
  if a is None:return None
  h.add(a);P=[1. if s==a else.0 for s in range(11)];ag=[1.-x for x in P];L,K=str(m.get("id")or""),str(m.get("conditionId")or"");p=ad.replace("Exact Margin:","").strip();q.append({"market_id":L,"condition_id":K,"token_id":C[0],"opp_token_id":C[1],"side":"YES","label":f"EM_Y[{p}]","fee_rate":U,"fee_exponent":S,"neg_risk":True,"end_ts":d,"payoff_vec":P,"strike":float(a)});v={"market_id":L,"condition_id":K,"token_id":C[1],"opp_token_id":C[0],"side":"NO","label":f"EM_N[{p}]","fee_rate":U,"fee_exponent":S,"neg_risk":True,"end_ts":d,"payoff_vec":ag,"strike":float(a),"question_index":Z};q.append(v)
  if 0<=a<=4:f.append(v)
  elif 5<=a<=9:g.append(v)
 if h!=set(range(11)):return None
 return{"event_id":str(parent_ev.get("id")or""),"em_event_id":str(em_ev.get("id")or""),"slug":str(parent_ev.get("slug")or""),"title":str(parent_ev.get("title")or""),"neg_risk_market_id":E,"end_ts":d,"legs":q,"ml_a_token":c[0],"ml_b_token":c[1],"ml_a_label":b[0],"ml_b_label":b[1],"team_a_em_no":f,"team_b_em_no":g}
@dataclass
class EsportsBo3Spec:event_id:str;slug:str;title:str;end_ts:float;team_a:str;team_b:str;ml_market_id:str;ml_condition_id:str;ml_a_token:str;ml_b_token:str;ml_fee_rate:float;ml_fee_exp:float;hc_market_id:str;hc_condition_id:str;hc_fav_is_a:bool;hc_minus_token:str;hc_plus_token:str;hc_fee_rate:float;hc_fee_exp:float;map1_a_token:Optional[str]=None;map1_b_token:Optional[str]=None;map1_resolved_winner:Optional[str]=None;map2_a_token:Optional[str]=None;map2_b_token:Optional[str]=None;map2_resolved_winner:Optional[str]=None;ou25_over_token:Optional[str]=None;ou25_under_token:Optional[str]=None;ou25_market_id:str="";ou25_condition_id:str="";ou25_fee_rate:float=.03
def parse_esports_bo3_event(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived"):return None
 J=str(ev.get("title")or"");y=ev.get("markets")or[];q=bool(re.search(r"\(\s*bo3\s*\)|\bbest\s+of\s+3\b",J,re.IGNORECASE));h=any(re.search(r"\bmap\s+[45]\b",str(m.get("groupItemTitle")or m.get("question")or""),re.IGNORECASE)for m in y)
 if h:return None
 F=any(str(m.get("sportsMarketType")or"").lower()=="totals"and abs(float(m.get("line")or 0)-2.5)<1e-6 for m in y if m.get("line")is not None)
 if not(q or F):return None
 A=(_parse_iso_ts(ev.get("startTime")or ev.get("endDate"))or.0)+3.5*3600.
 if now_ts is not None and A<now_ts+60.:return None
 r=next((m for m in y if str(m.get("sportsMarketType")or"").lower()=="moneyline"and not m.get("closed")),None);f=next((m for m in y if str(m.get("sportsMarketType")or"").lower()=="map_handicap"and not m.get("closed")and abs(abs(float(m.get("line")or 0))-1.5)<1e-6),None)
 if r is None or f is None:return None
 l=_parse_clob_tokens(r);k=[str(o).strip()for o in _parse_json_list(r.get("outcomes"))];d=_parse_clob_tokens(f);j=[str(o).strip()for o in _parse_json_list(f.get("outcomes"))]
 if not l or len(k)!=2 or not d or len(j)!=2:return None
 C,D=k[0],k[1];g,E=_norm_team(C),_norm_team(D);i,w=_norm_team(j[0]),_norm_team(j[1])
 if{g,E}!={i,w}:return None
 G=str(f.get("description")or"");K=str(f.get("groupItemTitle")or f.get("question")or"");a=None;e=re.search(r'resolve\s+to\s+"([^"]+)"\s+if\s+.+?\s+wins\s+2\s+or\s+more\s+maps',G,re.IGNORECASE)
 if e:
  H=_norm_team(e.group(1))
  if H==g:a=True
  elif H==E:a=False
 if a is None:
  B=_MAP_HC_PAIR_RE.search(K)
  if B:P=float(B.group(2));t=i if P<0 else w;a=(t==g)
 if a is None:return None
 s=g if a else E;p,u=(d[0],d[1])if i==s else(d[1],d[0]);O,N=_extract_market_fee_rate(r);M,L=_extract_market_fee_rate(f);c=EsportsBo3Spec(event_id=str(ev.get("id")or""),slug=str(ev.get("slug")or""),title=J,end_ts=A,team_a=C,team_b=D,ml_market_id=str(r.get("id")or""),ml_condition_id=str(r.get("conditionId")or""),ml_a_token=l[0],ml_b_token=l[1],ml_fee_rate=O,ml_fee_exp=N,hc_market_id=str(f.get("id")or""),hc_condition_id=str(f.get("conditionId")or""),hc_fav_is_a=a,hc_minus_token=p,hc_plus_token=u,hc_fee_rate=M,hc_fee_exp=L)
 def b(cm):
  Q=_parse_clob_tokens(cm);m=[_norm_team(str(x))for x in _parse_json_list(cm.get("outcomes"))];o=_parse_json_list(cm.get("outcomePrices"));S,T=None,None
  if Q and len(m)==2 and{m[0],m[1]}=={g,E}:S,T=(Q[0],Q[1])if m[0]==g else(Q[1],Q[0])
  R=None
  if len(o)==2 and len(m)==2:
   try:
    U,V=float(o[0]),float(o[1])
    if cm.get("closed")or(max(U,V)>=.995 and min(U,V)<=.005):
     if U>=.995 and V<=.005:R="A"if m[0]==g else"B"
     elif V>=.995 and U<=.005:R="A"if m[1]==g else"B"
   except(TypeError,Z6):pass
  return S,T,R
 for cm in y:
  I=str(cm.get("sportsMarketType")or"").lower();v=str(cm.get("groupItemTitle")or cm.get("question")or"").lower()
  if I=="child_moneyline":
   if"map 1"in v or"game 1"in v:c.map1_a_token,c.map1_b_token,c.map1_resolved_winner=b(cm)
   elif"map 2"in v or"game 2"in v:c.map2_a_token,c.map2_b_token,c.map2_resolved_winner=b(cm)
  elif I=="totals"and not cm.get("closed")and cm.get("line")is not None and abs(float(cm.get("line"))-2.5)<1e-6:
   n=_parse_clob_tokens(cm);z=[str(x).lower()for x in _parse_json_list(cm.get("outcomes"))]
   if n and len(z)==2:c.ou25_over_token=n[0]if"over"in z[0]else n[1];c.ou25_under_token=n[1]if"over"in z[0]else n[0];c.ou25_market_id=str(cm.get("id")or"");c.ou25_condition_id=str(cm.get("conditionId")or"");c.ou25_fee_rate,_=_extract_market_fee_rate(cm)
 return c
def _infer_live_map_winner(resolved_flag,tok_a,tok_b,books_by_token,*,allow_quote_inferred=False):
 if resolved_flag in("A","B"):return resolved_flag
 if not allow_quote_inferred or not tok_a or not tok_b:return None
 e=books_by_token.get(tok_a)or{};f=books_by_token.get(tok_b)or{};c=max((float(b.get("price",0))for b in(e.get("bids")or[])if float(b.get("size",0))>0),default=.0);d=max((float(b.get("price",0))for b in(f.get("bids")or[])if float(b.get("size",0))>0),default=.0);g=min((float(a.get("price",1))for a in(e.get("asks")or[])if float(a.get("size",0))>0),default=1.);h=min((float(a.get("price",1))for a in(f.get("asks")or[])if float(a.get("size",0))>0),default=1.)
 if c>=.992 and d<=.005 and h<=.015:return"A"
 if d>=.992 and c<=.005 and g<=.015:return"B"
 return None
def evaluate_api1_esports_bo3_opportunities(spec,books_by_token,best_asks,max_middle_cost_net=.988,*,allow_quote_inferred=False):
 v=[];q=[];p=_infer_live_map_winner(spec.map1_resolved_winner,spec.map1_a_token,spec.map1_b_token,books_by_token,allow_quote_inferred=allow_quote_inferred);y=_infer_live_map_winner(spec.map2_resolved_winner,spec.map2_a_token,spec.map2_b_token,books_by_token,allow_quote_inferred=allow_quote_inferred);i="B"if spec.hc_fav_is_a else"A";b=spec.team_b if spec.hc_fav_is_a else spec.team_a;d=spec.team_a if spec.hc_fav_is_a else spec.team_b;j=spec.ml_a_token if spec.hc_fav_is_a else spec.ml_b_token;r=spec.ml_b_token if spec.hc_fav_is_a else spec.ml_a_token
 if p==i:v.append({"mode":"API1_BO3_MAP1_PLUS15_LOCK","token_id":spec.hc_plus_token,"opp_token_id":spec.hc_minus_token,"market_id":spec.hc_market_id,"condition_id":spec.hc_condition_id,"fee_rate":spec.hc_fee_rate,"fee_exponent":spec.hc_fee_exp,"p_lock":.999,"side_label":"PLUS_1.5","display_label":f"{b} (+1.5 Maps) [Map 1 Won]","close_ts":spec.end_ts})
 a=True
 try:from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as l;s=l.snapshot.get("riskless_boxes",{});a=bool(s.get("enable_esports1_bo3_intermission_box",True)and s.get("enable_esports1_intermission_hc_total_box",True))
 except Exception:pass
 w="A"if spec.hc_fav_is_a else"B"
 if(a and p==w and y is None and spec.ou25_over_token and spec.ou25_under_token and spec.hc_minus_token and spec.hc_plus_token):
  g=best_asks.get(spec.map2_a_token)if spec.map2_a_token else None;h=best_asks.get(spec.map2_b_token)if spec.map2_b_token else None;c=bool(g is not None and h is not None and.15<=float(g)<=.85 and.15<=float(h)<=.85 and(float(g)+float(h))<=1.08)
  if c:
   e=best_asks.get(spec.hc_minus_token);o=best_asks.get(spec.ou25_over_token)
   if e is not None and o is not None:
    t=round(_net_unit_ask(e,spec.hc_fee_rate,spec.hc_fee_exp)+_net_unit_ask(o,spec.ou25_fee_rate,1.),4)
    if t<=max_middle_cost_net:q.append({"mode":"ESPORTS1_BO3_INTERMISSION_HANDICAP_TOTAL_BOX","event_id":spec.event_id,"title":spec.title,"box_cost_net":t,"post_m1_forfeit_immune":True,"close_ts":spec.end_ts,"leg_a":{"token_id":spec.hc_minus_token,"opp_token_id":spec.hc_plus_token,"condition_id":spec.hc_condition_id,"market_id":spec.hc_market_id,"side":"HANDICAP","label":f"{d}(-1.5)","fee_rate":spec.hc_fee_rate,"fee_exponent":spec.hc_fee_exp,"neg_risk":False,"strike":-1.5},"leg_b":{"token_id":spec.ou25_over_token,"opp_token_id":spec.ou25_under_token,"condition_id":spec.ou25_condition_id,"market_id":spec.ou25_market_id,"side":"TOTAL_OVER","label":"Over(2.5)","fee_rate":spec.ou25_fee_rate,"fee_exponent":1.,"neg_risk":False,"strike":2.5},"label":f"{spec.title[:38]}: {d}(-1.5) + Over 2.5 [1-0 Break]"})
   f=best_asks.get(spec.hc_plus_token);k=best_asks.get(spec.ou25_under_token)
   if f is not None and k is not None:
    u=round(_net_unit_ask(f,spec.hc_fee_rate,spec.hc_fee_exp)+_net_unit_ask(k,spec.ou25_fee_rate,1.),4)
    if u<=max_middle_cost_net:q.append({"mode":"ESPORTS1_BO3_INTERMISSION_HANDICAP_TOTAL_BOX","event_id":spec.event_id,"title":spec.title,"box_cost_net":u,"post_m1_forfeit_immune":True,"close_ts":spec.end_ts,"leg_a":{"token_id":spec.hc_plus_token,"opp_token_id":spec.hc_minus_token,"condition_id":spec.hc_condition_id,"market_id":spec.hc_market_id,"side":"HANDICAP","label":f"{b}(+1.5)","fee_rate":spec.hc_fee_rate,"fee_exponent":spec.hc_fee_exp,"neg_risk":False,"strike":1.5},"leg_b":{"token_id":spec.ou25_under_token,"opp_token_id":spec.ou25_over_token,"condition_id":spec.ou25_condition_id,"market_id":spec.ou25_market_id,"side":"TOTAL_UNDER","label":"Under(2.5)","fee_rate":spec.ou25_fee_rate,"fee_exponent":1.,"neg_risk":False,"strike":2.5},"label":f"{spec.title[:38]}: {b}(+1.5) + Under 2.5 [1-0 Break]"})
 if p in("A","B")and y in("A","B")and p!=y and spec.ou25_over_token and spec.ou25_under_token:v.append({"mode":"API1_BO3_1_1_OVER25_LOCK","token_id":spec.ou25_over_token,"opp_token_id":spec.ou25_under_token,"market_id":spec.ou25_market_id,"condition_id":spec.ou25_condition_id,"fee_rate":spec.ou25_fee_rate,"fee_exponent":1.,"p_lock":.998,"side_label":"OVER_2.5","display_label":f"{spec.title[:44]} Over 2.5 Maps [1-1 Split]","close_ts":spec.end_ts})
 n=best_asks.get(j);m=best_asks.get(spec.hc_plus_token)
 if n is not None and m is not None:
  x=round(_net_unit_ask(n,spec.ml_fee_rate,spec.ml_fee_exp)+_net_unit_ask(m,spec.hc_fee_rate,spec.hc_fee_exp),4)
  if x<=max_middle_cost_net:q.append({"mode":"API1_BO3_POST_M1_MIDDLE"if p==i else"API1_BO3_2_1_POLISH_MIDDLE","event_id":spec.event_id,"title":spec.title,"box_cost_net":x,"post_m1_forfeit_immune":(p==i),"close_ts":spec.end_ts,"leg_a":{"token_id":j,"opp_token_id":r,"condition_id":spec.ml_condition_id,"market_id":spec.ml_market_id,"side":"ML","label":f"ML[{d}]","fee_rate":spec.ml_fee_rate,"fee_exponent":spec.ml_fee_exp,"neg_risk":False,"strike":.0},"leg_b":{"token_id":spec.hc_plus_token,"opp_token_id":spec.hc_minus_token,"condition_id":spec.hc_condition_id,"market_id":spec.hc_market_id,"side":"HANDICAP","label":f"{b}(+1.5)","fee_rate":spec.hc_fee_rate,"fee_exponent":spec.hc_fee_exp,"neg_risk":False,"strike":1.5},"label":f"{spec.title[:42]}: ML[{d}] + {b}(+1.5)"})
 return{"single_leg_locks":v,"two_leg_boxes":q}
# ======================================================================================
# [14/16] MODULE: src/polymarket_research/riskless_frontier_v3_engine.py
# PURPOSE: Riskless Frontier v3 Engine (NFL Exact Margin/Spread, Subperiod Clinch, Deadline Ladder, Tennis Retirement-Safe Corridor, Multi-Sport Post-Review Clinch)
# ======================================================================================

Z1=getattr;Z6=ValueError;Z7=TypeError
import json;import math;import re;import time;import urllib.request;from dataclasses import dataclass,field;from datetime import datetime,timezone;from typing import Any,Dict,List,Optional,Tuple;from src.polymarket_research.riskless_frontier_v2_engine import(ESPN_NBA_SUMMARY_URL,NbaPlayerPropRung,NbaPlayerPropSlate,_infer_live_map_winner,_is_half_hook,_net_unit_bid,canon_player_name,find_state_matrix_dominance_boxes,parse_espn_nba_boxscore_players,parse_espn_nba_play_scoring_players,verify_negrisk_adapter_slate_sync);from src.polymarket_research.tradfi_sports_zero_fee_engine import(_SPREAD_FAV_RE,_extract_market_fee_rate,_net_unit_ask,_norm_team,_parse_clob_tokens,_parse_iso_ts,_walk_side_exact_shares);from src.polymarket_research.uma_nba_endgame_engine import(LiveNbaGameState,_canon_nba_team,_parse_json_list);LP2_MIDTERM_CORE_SLUGS=("republican-house-seats-after-the-2026-midterm-elections","republican-senate-seats-after-the-2026-midterm-elections-927","which-party-will-win-the-house-in-2026","which-party-will-win-the-senate-in-2026","balance-of-power-2026-midterms","republican-trifecta-with-supermajority-in-the-senate","who-wins-the-senate-pending-hormuz-agreement-before-the-midterms");LP2_TOSSUP_CUBE_SLUG="which-tossup-senate-states-will-republicans-win-ak-ia-ks-me-mi-oh-tx";LP2_TOSSUP_STATE_SLUGS={"AK":"alaska-senate-election-winner","IA":"iowa-senate-election-winner","KS":"kansas-senate-election-winner","ME":"maine-senate-election-winner","MI":"michigan-senate-election-winner","OH":"ohio-senate-election-winner","TX":"texas-senate-election-winner"};ESPN_SCOREBOARD_URLS={"SOCCER":("https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/esp.1/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/ger.1/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/ita.1/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/fra.1/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.europa/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/usa.1/scoreboard","https://site.api.espn.com/apis/site/v2/sports/soccer/ksa.1/scoreboard"),"NHL":("https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",),"NFL":("https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",),"CFB":("https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?limit=100",)};_EXT_PROP_TITLE_RE=re.compile(r"^(.+?):\s*(Steals|Blocks)\s+O/U\s+(\d+\.5)\b",re.IGNORECASE);_NFL_EM_BAND_RE=re.compile(r"Exact\s+Margin:\s*(.+?)\s+by\s+(\d+)(?:-(\d+)|\+)",re.IGNORECASE);_GENERIC_SPREAD_LINE_RE=re.compile(r"([+-]\d+\.5)\b");_SCALAR_MAG_RE=re.compile(r"(?:↑|above|over|at\s+least|more\s+than|exceeds?)?\s*\$?\s*(?<![a-zA-Z0-9_.\-])([0-9][0-9,]*(?:\.[0-9]+)?)(?![0-9,])\s*(?:([kmbt]|thousand|million|billion|trillion)\b)?(?!\.[0-9]|[a-zA-Z0-9_])",re.IGNORECASE);_COVERED_CRYPTO_PYTH_SLUG_RE=re.compile(r"\b(?:bitcoin|btc|ethereum|eth|solana|sol|xrp|dogecoin|doge|bnb|sui|cardano|avax" r"|wti|crude-oil|xauusd|xagusd|gold-gc|silver-si|spy-hit|spy-daily|nvidia-hit|nvda-multi" r"|apple-hit|aapl-multi|tesla-hit|tsla-multi|microsoft-hit|msft-multi|amazon-hit|google-hit" r"|palantir-hit|coin-hit|hood-hit|natural-gas-hit)\b",re.IGNORECASE);_RESET_WINDOW_VETO_RE=re.compile(r"\b(?:in\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)" r"|during\s+(?:the\s+)?(?:month|week|quarter|q[1-4])|between\s+[a-z]+\s+\d+\s+and\s+[a-z]+\s+\d+)\b",re.IGNORECASE);_MONTH_DATE_STRIP_RE=re.compile(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)" r"\s+\d{1,2}(?:,\s*20\d{2})?\b|\b20\d{2}-\d{2}-\d{2}\b|\bq[1-4]\s+20\d{2}\b",re.IGNORECASE);_TZ_DETECT_RE=re.compile(r"\b(ET|EDT|EST|UTC|GMT|PT|PDT|PST|CT|EET|CET|IRST|Iran\s+Standard\s+Time|Eastern\s+European\s+Time|Eastern\s+Time)\b",re.IGNORECASE)
def _add_truth_leg(legs,m,event_slug,tag_lbl,v_yes,v_no=None):
 if m.get("closed")or m.get("archived")or m.get("active")is False or m.get("acceptingOrders")is False:return
 a=_parse_clob_tokens(m)
 if not a:return
 f,e=_extract_market_fee_rate(m);b=_parse_iso_ts(m.get("endDate"))or.0;d=str(m.get("id")or"");c=str(m.get("conditionId")or"");g=bool(m.get("negRisk"))
 if v_no is None:v_no=[1.-x for x in v_yes]
 legs.append({"event_slug":event_slug,"market_id":d,"condition_id":c,"token_id":a[0],"opp_token_id":a[1],"side":"YES","label":f"YES[{tag_lbl}]","fee_rate":f,"fee_exponent":e,"neg_risk":g,"end_ts":b,"payoff_vec":v_yes,"strike":1.});legs.append({"event_slug":event_slug,"market_id":d,"condition_id":c,"token_id":a[1],"opp_token_id":a[0],"side":"NO","label":f"NO[{tag_lbl}]","fee_rate":f,"fee_exponent":e,"neg_risk":g,"end_ts":b,"payoff_vec":v_no,"strike":1.})
_HOUSE_SEAT_KEYS=("below 190","190-194","195-199","200-204","205-209","210-214","215-219","220-224","225-229","230+");_HOUSE_18_STATES=(tuple((b,ctrl)for b in range(6)for ctrl in("D","O"))+((6,"D"),(6,"R"),(6,"O"))+((7,"R"),(8,"R"),(9,"R")))
def build_lp2_house_seats_truth_legs(events_by_slug):
 a=events_by_slug.get("republican-house-seats-after-the-2026-midterm-elections")or{}
 if not a or a.get("closed"):return[]
 e=[];b=set()
 for m in a.get("markets")or[]:
  f=str(m.get("groupItemTitle")or m.get("question")or"").strip().lower();d=next((i for i,k in enumerate(_HOUSE_SEAT_KEYS)if f==k or k in f),None)
  if d is None:continue
  b.add(d);_add_truth_leg(e,m,"r_house_seats",f"HSeats:{_HOUSE_SEAT_KEYS[d]}",[1. if h==d else.0 for h,_ in _HOUSE_18_STATES])
 if len(b)<8:return[]
 g=events_by_slug.get("which-party-will-win-the-house-in-2026")or{}
 for m in g.get("markets")or[]:
  f=str(m.get("groupItemTitle")or"").strip().lower()
  if f=="democratic party":_add_truth_leg(e,m,"house_ctrl","House:Dem",[1. if c=="D"else.0 for _,c in _HOUSE_18_STATES])
  elif f=="republican party":_add_truth_leg(e,m,"house_ctrl","House:Rep",[1. if c=="R"else.0 for _,c in _HOUSE_18_STATES])
 return e
_SENATE_SEAT_KEYS=("≤47","48","49","50","51","52","53","54","55","56","57+");_SENATE_17_STATES=(tuple((b,ctrl,0)for b in range(2)for ctrl in("D","O"))+((2,"D",0),(2,"R",0),(2,"O",0))+((3,"D",0),(3,"R",0),(3,"O",0))+tuple((b,"R",0)for b in range(4,10))+((10,"R",0),(10,"R",1)))
def _match_senate_seat_idx(grp_raw):
 g=grp_raw.strip().lower().replace("<=","≤").replace(">=","")
 if"47"in g and("≤"in g or"below"in g or"less"in g or"under"in g):return 0
 if"57"in g and("+"in g or"more"in g or"above"in g):return 10
 for a,b in enumerate(_SENATE_SEAT_KEYS):
  if g==b:return a
 return None
def build_lp2_senate_seats_truth_legs(events_by_slug):
 a=events_by_slug.get("republican-senate-seats-after-the-2026-midterm-elections-927")or{}
 if not a or a.get("closed"):return[]
 e=[];b=set()
 for m in a.get("markets")or[]:
  h=str(m.get("groupItemTitle")or m.get("question")or"");d=_match_senate_seat_idx(h)
  if d is None:continue
  b.add(d);_add_truth_leg(e,m,"r_sen_seats",f"SSeats:{_SENATE_SEAT_KEYS[d]}",[1. if i==d else.0 for i,_,_ in _SENATE_17_STATES])
 if len(b)<9:return[]
 f=events_by_slug.get("which-party-will-win-the-senate-in-2026")or{}
 for m in f.get("markets")or[]:
  h=str(m.get("groupItemTitle")or"").strip().lower()
  if h=="democratic party":_add_truth_leg(e,m,"sen_ctrl","Sen:Dem",[1. if c=="D"else.0 for _,c,_ in _SENATE_17_STATES])
  elif h=="republican party":_add_truth_leg(e,m,"sen_ctrl","Sen:Rep",[1. if c=="R"else.0 for _,c,_ in _SENATE_17_STATES])
 g=events_by_slug.get("republican-trifecta-with-supermajority-in-the-senate")or{}
 for m in g.get("markets")or[]:_add_truth_leg(e,m,"trifecta_60","R_Trifecta60",[float(i)for _,_,i in _SENATE_17_STATES])
 return e
def build_lp2_pending_senate_conditional_groups(conditional_events,senate_ev):
 if not senate_ev or senate_ev.get("closed"):return[]
 e=[];a=((1,"R",0),(1,"D",0),(1,"O",0),(1,"O",1),(0,"R",1),(0,"D",1),(0,"O",1))
 for l in conditional_events:
  d=str(l.get("slug")or"").lower()
  if not d.startswith("who-wins-the-senate-pending-")or"pending-oil"in d:continue
  if l.get("closed")or not l.get("negRisk")or l.get("negRiskAugmented",True):continue
  k=[m for m in(l.get("markets")or[])if not m.get("closed")]
  if len(k)!=3:continue
  h,f,i=None,None,None
  for m in k:
   g=str(m.get("groupItemTitle")or m.get("question")or"").lower()
   if g.startswith("no "):i=m
   elif"r senate"in g or"republican"in g:h=m
   elif"d senate"in g or"democrat"in g:f=m
  if not(h and f and i):continue
  b=[];j=d.replace("who-wins-the-senate-pending-","")[:22];_add_truth_leg(b,h,d,f"{j}:Y&RSen",[1. if(c==1 and s=="R")else.0 for c,s,_ in a]);_add_truth_leg(b,f,d,f"{j}:Y&DSen",[1. if(c==1 and s=="D")else.0 for c,s,_ in a]);_add_truth_leg(b,i,d,f"{j}:NoCond",[float(p)for _,_,p in a])
  for n in senate_ev.get("markets")or[]:
   o=str(n.get("groupItemTitle")or"").strip().lower()
   if o=="democratic party":_add_truth_leg(b,n,"sen_ctrl","Sen:Dem",[1. if s=="D"else.0 for _,s,_ in a])
   elif o=="republican party":_add_truth_leg(b,n,"sen_ctrl","Sen:Rep",[1. if s=="R"else.0 for _,s,_ in a])
  if len(b)>=8:e.append((f"COND_{j.upper()}",b))
 return e
def build_lp2_tossup_state_implication_groups(events_by_slug):
 i=events_by_slug.get(LP2_TOSSUP_CUBE_SLUG)or{}
 if not i or i.get("closed"):return[]
 b=[m for m in(i.get("markets")or[])if not m.get("closed")]
 if not b:return[]
 q=next((m for m in b if str(m.get("groupItemTitle")or"").strip().lower()=="all 7"),None);s=next((m for m in b if str(m.get("groupItemTitle")or"").strip().lower()in("none","0","no states")),None);h=set(LP2_TOSSUP_STATE_SLUGS.keys());g={}
 for m in b:
  t=str(m.get("groupItemTitle")or"").upper();l={c for c in h if re.search(rf"\b{c}\b",t)}
  if len(l)==6:r=next(iter(h-l));g[r]=m
 d=[(so,o6)for so in("NAMED_R","OTHER_R","NAMED_D","OTHER_NON_R")for o6 in(True,False)];p=[]
 for a,j in LP2_TOSSUP_STATE_SLUGS.items():
  o=events_by_slug.get(j)or{}
  if not o or o.get("closed"):continue
  k=[];f=[];e=[]
  for m in o.get("markets")or[]:
   if m.get("closed"):continue
   n=str(m.get("groupItemTitle")or"").strip()
   if re.search(r"^(?:person|option|candidate|party)\s+[a-z0-9]{1,2}$",n,re.I)or"other"in n.lower():continue
   if"(r)"in n.lower()or(a=="AK"and"sullivan"in n.lower()):f.append((n,m))
   elif"(d)"in n.lower()or(a=="AK"and"peltola"in n.lower()):e.append((n,m))
  if len(f)==1:_add_truth_leg(k,f[0][1],j,f"{a}:{f[0][0][:18]}",[1. if so=="NAMED_R"else.0 for so,_ in d])
  if len(e)==1:_add_truth_leg(k,e[0][1],j,f"{a}:{e[0][0][:18]}",[1. if so=="NAMED_D"else.0 for so,_ in d])
  if q is not None:_add_truth_leg(k,q,LP2_TOSSUP_CUBE_SLUG,"Tossups:All7",[1. if(so in("NAMED_R","OTHER_R")and o6)else.0 for so,o6 in d])
  if a in g:_add_truth_leg(k,g[a],LP2_TOSSUP_CUBE_SLUG,f"Tossups:6Excl{a}",[1. if(so in("NAMED_D","OTHER_NON_R")and o6)else.0 for so,o6 in d])
  if s is not None:pass
  if len(k)>=6:p.append((f"TOSSUP_{a}",k))
 return p
def detect_lp2_seat_convert_implication_arbs(events_by_slug,books_by_token,target_budget_usd=120.,max_synthetic_box_cost_net=.992,min_shares=6,rpc_url=None):
 K=[];G=[("LP2_HOUSE_CONVERT_POLISH_MIDDLE","republican-house-seats-after-the-2026-midterm-elections","which-party-will-win-the-house-in-2026",10,{"220-224","225-229","230+"},"House:Rep (218-219 $2x Middle)"),("LP2_SENATE_CONVERT_POLISH_MIDDLE","republican-senate-seats-after-the-2026-midterm-elections-927","which-party-will-win-the-senate-in-2026",11,{"51","52","53","54","55","56","57+"},"Sen:Rep (50-Seat $2x Middle)")]
 for L,i,s,H,e,k in G:
  j=events_by_slug.get(i)or{};I=events_by_slug.get(s)or{}
  if not j or not I or j.get("closed")or I.get("closed"):continue
  if not j.get("negRisk")or j.get("negRiskAugmented",True):continue
  v=str(j.get("negRiskMarketID")or"").strip().lower();A=j.get("markets")or[]
  if len(A)!=H:continue
  J,F,_=verify_negrisk_adapter_slate_sync(v,H,rpc_url=rpc_url)
  if not J:continue
  q=float(F)/1e4;r=next((m for m in(I.get("markets")or[])if str(m.get("groupItemTitle")or"").strip().lower()=="republican party"and not m.get("closed")),None)
  if r is None:continue
  n=_parse_clob_tokens(r)
  if not n:continue
  f=n[0];C,B=_extract_market_fee_rate(r);b=[]
  for N,m in enumerate(A):
   grp=str(m.get("groupItemTitle")or"").strip().lower()
   if grp in e:
    P=_parse_clob_tokens(m)
    if not P:break
    E=str(m.get("questionID")or"").strip().lower();y=int(E[64:],16)if(len(E)==66 and E.startswith("0x")and E[:64]==v[:64])else N;fr_m,fe_m=_extract_market_fee_rate(m);b.append((y,grp,P[1],fr_m,fe_m,str(m.get("id")or"")))
  if len(b)!=len(e):continue
  u=len(b);D=int(math.floor(min(80.,target_budget_usd)))
  if D<min_shares:continue
  c=float(D)
  for _,_,n_tok,_,_,_ in b:O=(books_by_token.get(n_tok)or{}).get("asks")or[];c=min(c,sum(float(x.get("size",0))for x in O if float(x.get("price",0))>0))
  l=(books_by_token.get(f)or{}).get("asks")or[];c=min(c,sum(float(x.get("size",0))for x in l if float(x.get("price",0))>0));g=int(math.floor(c))
  if g<min_shares:continue
  h=g*(1.-q);z=_walk_side_exact_shares(l,h,C,B,is_ask=True)
  if z is None:continue
  d=[];M=True
  for y,grp,n_tok,fr_m,fe_m,mid_m in b:
   Q=_walk_side_exact_shares((books_by_token.get(n_tok)or{}).get("asks")or[],float(g),fr_m,fe_m,is_ask=True)
   if Q is None:M=False;break
   d.append((y,grp,n_tok,fr_m,fe_m,mid_m,Q))
  if not M:continue
  t=sum(w["net_per_share"]for*_,w in d);p=float(u-1)*(1.-q);a=(t-p)/max(1e-6,(1.-q))+float(z["net_per_share"])
  if a<=max_synthetic_box_cost_net:o=[{"token_id":n_tok,"market_id":mid_m,"side":"NO","label":f"NO[{grp}]","fee_rate":float(fr_m or.0),"fee_exponent":float(fe_m or 1.)}for _,grp,n_tok,fr_m,fe_m,mid_m,_ in d]+[{"token_id":f,"market_id":str(r.get("id")or""),"side":"YES","label":f"YES[{k}]","fee_rate":C,"fee_exponent":B}];K.append({"mode":L,"seat_slug":i,"neg_risk_market_id":v,"m_no_legs":u,"index_set_int":sum(1<<R for R,*_ in d),"shares_in":g,"shares_out":round(h,4),"synthetic_box_cost_net":round(a,4),"guaranteed_floor_edge_ps":round(1.-a,4),"l1_usd":round(min([w["l1_usd"]for*_,w in d]+[z["l1_usd"]]),2),"close_ts":_parse_iso_ts(j.get("endDate"))or.0,"legs":o,"label":f"{L}: CONV({u}xNO)+YES[{k}] @ {a:.4f}"})
 return K
@dataclass
class NbaSubperiodMarketSpec:event_id:str;market_id:str;condition_id:str;period_scope:str;kind:str;line:Optional[float];team_side:Optional[str];tok_0:str;tok_1:str;out_0:str;out_1:str;fee_rate:float;settle_est_ts:float;display_title:str;neg_risk:bool=False;fee_exponent:float=1.
@dataclass
class NbaSubperiodAndExtPropSlate:event_id:str;slug:str;title:str;tipoff_ts:float;settle_est_ts:float;home_team:str;away_team:str;ext_props_by_player_stat:Dict[Tuple[str,str],List[NbaPlayerPropRung]]=field(default_factory=dict);subperiod_markets:List[NbaSubperiodMarketSpec]=field(default_factory=list)
_NBA_SUBPERIOD_SMT_MAP={"first_half_moneyline":("1H","ML"),"q1_moneyline":("Q1","ML"),"first_half_spreads":("1H","SPREAD"),"q1_spreads":("Q1","SPREAD"),"q2_spreads":("Q2","SPREAD"),"q3_spreads":("Q3","SPREAD"),"first_half_totals":("1H","TOTAL"),"q1_totals":("Q1","TOTAL"),"q2_totals":("Q2","TOTAL"),"q3_totals":("Q3","TOTAL"),"q4_totals":("Q4","TOTAL"),"team_totals":("FG","TEAM_TOTAL"),"first_half_team_totals":("1H","TEAM_TOTAL"),"second_half_team_totals":("2H","TEAM_TOTAL")}
def parse_nba_subperiod_and_ext_props(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived"):return None
 E=str(ev.get("slug")or"").lower()
 if not E.startswith("nba-")or E.endswith("-exact-margin"):return None
 B=str(ev.get("title")or"");s=re.split(r"\s+(?:vs\.?|@)\s+",B,maxsplit=1,flags=re.IGNORECASE)
 if len(s)!=2:return None
 a,b=_canon_nba_team(s[0]),_canon_nba_team(s[1]);l=_parse_iso_ts(ev.get("startTime")or ev.get("gameStartTime")or ev.get("endDate"))or.0
 if l<=.0 or(now_ts is not None and l<now_ts-8.*3600.):return None
 p=l+3.25*3600.;q=str(ev.get("id")or"");d={};h=[]
 for m in ev.get("markets")or[]:
  if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
  P,O=_extract_market_fee_rate(m);j=_parse_clob_tokens(m);g=[str(o).strip()for o in _parse_json_list(m.get("outcomes"))]
  if not j or len(g)!=2:continue
  J=str(m.get("sportsMarketType")or"").strip().lower();t=str(m.get("groupItemTitle")or m.get("question")or"").strip()
  if J in("steals","blocks")and[o.lower()for o in g]==["yes","no"]:
   D=_EXT_PROP_TITLE_RE.match(t);f=m.get("line");F=float(f)if f is not None else(float(D.group(3))if D else float("nan"))
   if D and _is_half_hook(F)and F>=.5:
    I=D.group(1).strip();S=canon_player_name(I)
    if S:d.setdefault((S,J),[]).append(NbaPlayerPropRung(event_id=q,event_slug=E,game_title=B,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),player_name=I,player_key=S,stat_type=J,line=F,yes_token=j[0],no_token=j[1],fee_rate=P,tipoff_ts=l,settle_est_ts=p,home_team=b,away_team=a,fee_exponent=O))
   continue
  if J not in _NBA_SUBPERIOD_SMT_MAP:continue
  e,x=_NBA_SUBPERIOD_SMT_MAP[J];u={"Q1":.75,"Q2":1.35,"1H":1.35,"Q3":2.15}.get(e,3.25)*3600.;i=l+u
  if x=="ML":
   N,R=_canon_nba_team(g[0]),_canon_nba_team(g[1])
   if{N,R}!={a,b}:continue
   h.append(NbaSubperiodMarketSpec(q,str(m.get("id")or""),str(m.get("conditionId")or""),e,"ML",.0,N,j[0],j[1],g[0],g[1],P,i,t or f"{e} ML",bool(m.get("negRisk")),O))
  elif x=="SPREAD":
   f=m.get("line")
   if f is None:continue
   F=abs(float(f))
   if not _is_half_hook(F):continue
   N,R=_canon_nba_team(g[0]),_canon_nba_team(g[1])
   if{N,R}!={a,b}:continue
   K=str(m.get("question")or t);A=_SPREAD_FAV_RE.search(K);c=None
   if A:
    v=_canon_nba_team(A.group(1));Q=float(A.group(2))
    if v in(a,b):c=v if Q<0 else(b if v==a else a)
   if c is None:
    L=str(m.get("description")or"");M=re.search(r'resolve\s+to\s+"([^"]+)"\s+if\s+.+?\s+(?:wins|outscores).+?\s+by\s+(\d+)\s+or\s+more',L,re.I)
    if M:
     C=_canon_nba_team(M.group(1))
     if C in(a,b):c=C
   if c is None:continue
   if N==c:H,G,z,y=j[0],j[1],g[0],g[1]
   else:H,G,z,y=j[1],j[0],g[1],g[0]
   h.append(NbaSubperiodMarketSpec(q,str(m.get("id")or""),str(m.get("conditionId")or""),e,"SPREAD",F,c,H,G,z,y,P,i,f"{e} {z}(-{F})/{y}(+{F})",bool(m.get("negRisk")),O))
  elif x in("TOTAL","TEAM_TOTAL"):
   f=m.get("line")
   if f is None:continue
   F=float(f)
   if F<=.0 or not _is_half_hook(F):continue
   if not(g[0].lower().startswith("over")and g[1].lower().startswith("under")):continue
   w=None
   if x=="TEAM_TOTAL":
    n=(str(m.get("question")or t)).split("O/U")[0];T=a in _canon_nba_team(n)or _norm_team(s[0])in _norm_team(n);U=b in _canon_nba_team(n)or _norm_team(s[1])in _norm_team(n)
    if T==U:continue
    w=a if T else b
   h.append(NbaSubperiodMarketSpec(q,str(m.get("id")or""),str(m.get("conditionId")or""),e,x,F,w,j[0],j[1],"Over","Under",P,i,t or f"{e} O/U {F}",bool(m.get("negRisk")),O))
 for k in d:d[k].sort(key=lambda r:r.line)
 if not d and not h:return None
 return NbaSubperiodAndExtPropSlate(event_id=q,slug=E,title=B,tipoff_ts=l,settle_est_ts=p,home_team=b,away_team=a,ext_props_by_player_stat=d,subperiod_markets=h)
def detect_sp4_subperiod_and_ext_prop_boxes(slate,best_asks,max_box_cost_net=.992):
 v=[]
 for(_,p),q in slate.ext_props_by_player_stat.items():
  for i in range(len(q)):
   b=q[i];u=best_asks.get(b.yes_token)
   if u is None or not(.02<=u<=.98):continue
   for j in range(i+1,len(q)):
    e=q[j]
    if e.line<=b.line+.1:continue
    t=best_asks.get(e.no_token)
    if t is None or not(.02<=t<=.98):continue
    l=round(float(u)+float(t),4);c=round(_net_unit_ask(float(u),b.fee_rate,b.fee_exponent)+_net_unit_ask(float(t),e.fee_rate,e.fee_exponent),4)
    if c<=max_box_cost_net:v.append({"mode":"SP4_EXT_PROP_POLISH_MIDDLE","event_id":slate.event_id,"slug":slate.slug,"title":slate.title,"box_cost_gross":l,"box_cost_net":c,"close_ts":slate.settle_est_ts,"leg_a":{"token_id":b.yes_token,"opp_token_id":b.no_token,"condition_id":b.condition_id,"market_id":b.market_id,"side":"YES","label":f"{b.player_name} {p.upper()} O{b.line}","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"strike":b.line,"end_ts":b.settle_est_ts},"leg_b":{"token_id":e.no_token,"opp_token_id":e.yes_token,"condition_id":e.condition_id,"market_id":e.market_id,"side":"NO","label":f"{e.player_name} {p.upper()} U{e.line}","fee_rate":e.fee_rate,"fee_exponent":e.fee_exponent,"neg_risk":False,"strike":e.line,"end_ts":e.settle_est_ts},"label":f"{b.player_name} {p} O{b.line} + U{e.line}"})
 for w in("1H","Q1"):
  A=[m for m in slate.subperiod_markets if m.period_scope==w and m.kind=="ML"];B=[m for m in slate.subperiod_markets if m.period_scope==w and m.kind=="SPREAD"]
  if not A or not B:continue
  d=A[0];C=d.team_side;D=slate.home_team if C==slate.away_team else slate.away_team;g={C:(d.tok_0,d.tok_1,d.out_0),D:(d.tok_1,d.tok_0,d.out_1)}
  for a in B:
   y=a.team_side
   if y not in g or a.line is None or a.line<.5:continue
   h,r,o=g[y];f,k,n=a.tok_1,a.tok_0,a.out_1;z=best_asks.get(h);s=best_asks.get(f)
   if z is None or s is None:continue
   l=round(float(z)+float(s),4);c=round(_net_unit_ask(float(z),d.fee_rate,d.fee_exponent)+_net_unit_ask(float(s),a.fee_rate,a.fee_exponent),4)
   if c<=max_box_cost_net:v.append({"mode":f"SP4_{w}_ML_SPREAD_MIDDLE","event_id":slate.event_id,"slug":slate.slug,"title":slate.title,"box_cost_gross":l,"box_cost_net":c,"close_ts":a.settle_est_ts,"leg_a":{"token_id":h,"opp_token_id":r,"condition_id":d.condition_id,"market_id":d.market_id,"side":"ML_FAV","label":f"{w} ML[{o}]","fee_rate":d.fee_rate,"fee_exponent":d.fee_exponent,"neg_risk":bool(d.neg_risk),"strike":.0,"end_ts":d.settle_est_ts},"leg_b":{"token_id":f,"opp_token_id":k,"condition_id":a.condition_id,"market_id":a.market_id,"side":"DOG_PLUS","label":f"{w} {n}(+{a.line})","fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":bool(a.neg_risk),"strike":a.line,"end_ts":a.settle_est_ts},"label":f"{slate.title}: {w} ML[{o}] + {n}(+{a.line})"})
 v.sort(key=lambda x:float(x["box_cost_net"]));return v
def parse_espn_nba_extended_summary(summary_json):
 e={}
 for s in((summary_json or{}).get("boxscore")or{}).get("players")or[]:
  for h in s.get("statistics")or[]:
   x=[str(k)for k in(h.get("keys")or[])];o=next((i for i,k in enumerate(x)if k=="minutes"),-1);p=next((i for i,k in enumerate(x)if k=="steals"),-1);n=next((i for i,k in enumerate(x)if k=="blocks"),-1)
   for E in h.get("athletes")or[]:
    if E.get("didNotPlay"):continue
    C=canon_player_name(str((E.get("athlete")or{}).get("displayName")or""));q=E.get("stats")or[]
    if not C or not q:continue
    if 0<=o<len(q)and str(q[o]).strip()in("","0","0:00","--"):continue
    B={}
    try:
     if 0<=p<len(q):B["steals"]=int(str(q[p]).split("-")[0])
     if 0<=n<len(q):B["blocks"]=int(str(q[n]).split("-")[0])
    except Z6:continue
    if B:e[C]=B
 d={"home":{},"away":{}};m,l=0,0;r,a=0,.0;v,f,b="pre",False,False;u=((summary_json or{}).get("header")or{}).get("competitions")or[]
 if u:
  G=u[0];j=G.get("status")or{};c=j.get("type")or{};r=int(j.get("period")or 0);v=str(c.get("state")or"pre").lower();f=bool(c.get("completed"));z=str(c.get("description")or c.get("name")or"").lower();b="halftime"in z;g=str(j.get("displayClock")or"")
  if":"in g:
   try:I,J=g.split(":",1);a=float(I)*60.+float(J)
   except Z6:a=.0
  for w in G.get("competitors")or[]:
   H="home"if str(w.get("homeAway")or"").lower()=="home"else"away"
   try:y=int(float(w.get("score")or 0))
   except(Z7,Z6):y=0
   if H=="home":m=y
   else:l=y
   for A,F in enumerate(w.get("linescores")or[]):
    D=int(F.get("period")or(A+1));t=F.get("value")if F.get("value")is not None else F.get("displayValue")
    try:d[H][D]=int(float(t))
    except(Z7,Z6):pass
 return{"player_ext":e,"play_stats":parse_espn_nba_play_scoring_players(summary_json),"linescores":d,"home_score":m,"away_score":l,"period":r,"clock_sec":a,"state":v,"completed":f,"is_halftime":b}
def fetch_espn_nba_full_summary_sync(espn_game_id,timeout=5.):c=ESPN_NBA_SUMMARY_URL.format(game_id=espn_game_id);b=urllib.request.Request(c,headers={"User-Agent":"DominusSportsOracle/1.0"});a=json.loads(urllib.request.urlopen(b,timeout=timeout).read().decode("utf-8"));return parse_espn_nba_boxscore_players(a),parse_espn_nba_extended_summary(a)
def evaluate_sp4_subperiod_and_ext_locks(slate,ext_summary):
 z=str(ext_summary.get("state")or"pre")
 if z not in("in","post"):return[]
 b=bool(ext_summary.get("completed")and z=="post");y=bool(ext_summary.get("is_halftime"));h=int(ext_summary.get("period")or 0);p=float(ext_summary.get("clock_sec")or 720.);o=(ext_summary.get("linescores")or{}).get("home")or{};n=(ext_summary.get("linescores")or{}).get("away")or{};u=int(ext_summary.get("home_score")or 0);t=int(ext_summary.get("away_score")or 0);i=[]
 def l(p_scope):
  if p_scope=="FG":return t,u,b
  if p_scope in("Q1","Q2","Q3","Q4"):
   q=int(p_scope[1])
   if q not in n or q not in o:return None,None,False
   K=b or(q==1 and y)or(h>q and(p<=6e2 or h>=q+2));return n[q],o[q],K
  if p_scope=="1H":
   if 1 not in n or 1 not in o:return None,None,False
   L=n.get(1,0)+n.get(2,0);N=o.get(1,0)+o.get(2,0);K=b or(2 in n and 2 in o and(h>=3 or y));return L,N,K
  if p_scope=="2H":
   if h<3:return None,None,False
   M=sum(v for k,v in n.items()if k>=3);O=sum(v for k,v in o.items()if k>=3);return M,O,b
  return None,None,False
 for a in slate.subperiod_markets:
  B,C,e=l(a.period_scope)
  if B is None or C is None:continue
  c={slate.away_team:B,slate.home_team:C}
  if a.kind in("TOTAL","TEAM_TOTAL")and a.line is not None:
   d=(B+C)if a.kind=="TOTAL"else c.get(a.team_side or"",-1)
   if d<0:continue
   if e:
    w=.5 if(b or h>=(int(a.period_scope[1])+2 if a.period_scope.startswith("Q")else 4))else 1.5
    if abs(float(d)-a.line)>=w:g=float(d)>a.line;i.append({"mode":f"SP4_{a.period_scope}_SETTLED_TOTAL_LOCK","market_id":a.market_id,"condition_id":a.condition_id,"token_id":a.tok_0 if g else a.tok_1,"opp_token_id":a.tok_1 if g else a.tok_0,"side_label":"OVER"if g else"UNDER","display_label":f"{a.display_title} [{'OVER'if g else'UNDER'} {d} settled]","fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":bool(a.neg_risk),"p_lock":.999,"close_ts":a.settle_est_ts})
    continue
   if d>=int(math.floor(a.line))+3:i.append({"mode":f"SP4_{a.period_scope}_LIVE_OVER_CLINCH","market_id":a.market_id,"condition_id":a.condition_id,"token_id":a.tok_0,"opp_token_id":a.tok_1,"side_label":"OVER","display_label":f"{a.display_title} [Live pts={d} >= {int(math.floor(a.line))+3}]","fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":bool(a.neg_risk),"p_lock":.998,"close_ts":a.settle_est_ts})
  elif e and a.kind=="SPREAD"and a.line is not None and a.team_side in c:
   x=a.team_side;E=slate.home_team if x==slate.away_team else slate.away_team;f=float(c[x]-c[E])
   if abs(f-a.line)>=(.5 if b else 1.5):m=f>a.line;i.append({"mode":f"SP4_{a.period_scope}_SETTLED_SPREAD_LOCK","market_id":a.market_id,"condition_id":a.condition_id,"token_id":a.tok_0 if m else a.tok_1,"opp_token_id":a.tok_1 if m else a.tok_0,"side_label":a.out_0 if m else a.out_1,"display_label":f"{a.display_title} [Margin={f:+.0f} settled]","fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":bool(a.neg_risk),"p_lock":.999,"close_ts":a.settle_est_ts})
  elif e and a.kind=="ML"and a.team_side in c:
   I=a.team_side;J=slate.home_team if I==slate.away_team else slate.away_team;A=c[I]-c[J]
   if abs(A)>=(1 if b else 2):j=A>0;i.append({"mode":f"SP4_{a.period_scope}_SETTLED_ML_LOCK","market_id":a.market_id,"condition_id":a.condition_id,"token_id":a.tok_0 if j else a.tok_1,"opp_token_id":a.tok_1 if j else a.tok_0,"side_label":a.out_0 if j else a.out_1,"display_label":f"{a.display_title} [{a.out_0 if j else a.out_1} +{abs(A)} settled]","fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":bool(a.neg_risk),"p_lock":.999,"close_ts":a.settle_est_ts})
 if b:
  F=ext_summary.get("player_ext")or{}
  for(H,s),G in slate.ext_props_by_player_stat.items():
   r=(F.get(H)or{}).get(s)
   if r is None:continue
   for D in G:
    if int(r)>=int(math.floor(D.line))+2:i.append({"mode":"SP4_FINAL_EXT_STAT_LOCK","market_id":D.market_id,"condition_id":D.condition_id,"token_id":D.yes_token,"opp_token_id":D.no_token,"side_label":"YES","display_label":f"{D.player_name} {s} O{D.line} [Final={r}]","fee_rate":D.fee_rate,"fee_exponent":D.fee_exponent,"neg_risk":False,"p_lock":.998,"close_ts":D.settle_est_ts})
 return i
@dataclass
class MonotonicRung:market_id:str;condition_id:str;label:str;order_val:float;end_ts:float;yes_token:str;no_token:str;fee_rate:float;fee_exponent:float;clause_key:str;neg_risk:bool=False;question:str="";description:str=""
@dataclass
class CalendarOrScalarLadderSpec:event_id:str;slug:str;title:str;ladder_kind:str;rungs:List[MonotonicRung]
def _canon_clause_stem(desc,group_title):
 s=str(desc or"").lower().replace("“",'"').replace("”",'"').replace("’","'");b=_TZ_DETECT_RE.search(desc or"");a=(b.group(1).upper().replace(" ","_")if b else"NO_TZ");c=str(group_title or"").strip().lower()
 if c and len(c)>=2:s=s.replace(c," <RUNG> ")
 s=_MONTH_DATE_STRIP_RE.sub(" <DATE> ",s);s=re.sub(r"\$\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:[kmbt]|thousand|million|billion|trillion)?\b"," <STRIKE> ",s);s=re.sub(r"\b(greater\s+than|at\s+least|more\s+than|above|over|exceeds?)\s+[0-9][0-9,]*(?:\.[0-9]+)?\s*%?",r"\1 <STRIKE>",s);s=re.sub(r"\s+"," ",s).strip();return s,a
_MONTH_MAP_CAL1={"january":1,"jan":1,"february":2,"feb":2,"march":3,"mar":3,"april":4,"apr":4,"may":5,"june":6,"jun":6,"july":7,"jul":7,"august":8,"aug":8,"september":9,"sep":9,"sept":9,"october":10,"oct":10,"november":11,"nov":11,"december":12,"dec":12}
def _parse_group_label_date_ts(lbl,ref_end_ts):
 e=list(re.finditer(r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:,\s*(20\d{2}))?\b",str(lbl or""),re.IGNORECASE))
 if not e:return None
 m=e[-1];i=_MONTH_MAP_CAL1.get(m.group(1).lower());j=int(m.group(2))
 if not i:return None
 f=max(1.,float(ref_end_ts))
 if m.group(3):
  try:return datetime(int(m.group(3)),i,j,23,59,59,tzinfo=timezone.utc).timestamp()
  except Z6:return None
 d=datetime.fromtimestamp(f,tz=timezone.utc).year;a=[];b=[]
 for g in(d-1,d,d+1):
  try:c=datetime(g,i,j,23,59,59,tzinfo=timezone.utc).timestamp()
  except Z6:continue
  b.append(c)
  if c<=f+2.*86400.:a.append(c)
 h=a if a else b
 if not h:return None
 return min(h,key=lambda k:abs(k-f))
def _parse_scalar_strike(lbl):
 s=str(lbl or"").strip()
 if re.search(r"(?:↓|\bbelow\b|\bunder\b|\bless\s+than\b|\bat\s+most\b|\bfewer\s+than\b|\bbetween\b)",s,re.IGNORECASE):return None
 m=_SCALAR_MAG_RE.search(s)
 if not m:return None
 c=float(m.group(1).replace(",",""));b=(m.group(2)or"").lower();a={"k":1e3,"thousand":1e3,"m":1e6,"million":1e6,"b":1e9,"billion":1e9,"t":1e12,"trillion":1e12}.get(b,1.);return c*a
def parse_cal1_monotonic_ladder_event(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived")or ev.get("negRisk"):return[]
 y=str(ev.get("slug")or"");q=str(ev.get("title")or"")
 if _COVERED_CRYPTO_PYTH_SLUG_RE.search(y)or _COVERED_CRYPTO_PYTH_SLUG_RE.search(q):return[]
 s=[m for m in(ev.get("markets")or[])if not m.get("closed")and not m.get("archived")and m.get("acceptingOrders")is not False]
 if len(s)<2:return[]
 if any(m.get("sportsMarketType")for m in s):return[]
 l,f=y.lower(),q.lower();j=str(s[0].get("description")or"");c=j.lower();b=bool(_RESET_WINDOW_VETO_RE.search(f)or _RESET_WINDOW_VETO_RE.search(l.replace("-"," ")));a=None
 if not b and("continues-through"in l or"continues through"in f or("remains in effect"in c and"through"in c)or('resolve to "no" if'in c.replace("“",'"').replace("”",'"')and"by the specified date"in c)):a="SURVIVAL"
 elif not b and(any(k in l for k in("-by","before-"))or any(k in f for k in(" by "," before "))):
  if"resolve"in c and("by "in c or"before "in c or"between market creation and"in c):a="DEADLINE_BY"
 elif any(k in f for k in("fdv above","total commitments","market cap above","box office","revenue above","rotten tomatoes","tomatometer","valuation")):a="SCALAR_ABOVE"
 if a is None:return[]
 h={}
 for m in s:
  D=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))];A=_parse_clob_tokens(m)
  if D!=["yes","no"]or not A:continue
  g=str(m.get("description")or"")
  if len(g)<60:continue
  C=str(m.get("groupItemTitle")or m.get("question")or"").strip();E,B=_canon_clause_stem(g,C);d=_parse_iso_ts(m.get("endDate"))or.0
  if d<=.0 or(now_ts is not None and d<now_ts+120.):continue
  if a in("SURVIVAL","DEADLINE_BY"):
   e=_parse_group_label_date_ts(C,d)
   if e is not None and abs(e-d)>14.*86400.:
    if d<e-2.*86400.:continue
    p=e
   else:p=e if e is not None else d
  else:
   n=g.lower()
   if not any(w in n for w in("above","greater than","exceed","at least","more than","over ","or higher")):continue
   if re.search(r"\b(?:less\s+than\s+\$|fewer\s+than|at\s+most)\b",n):continue
   z=_parse_scalar_strike(C)
   if z is None or z<=.0:continue
   p=z
  I,H=_extract_market_fee_rate(m);G=f"{B}::{E[:220]}";h.setdefault(G,[]).append(MonotonicRung(market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),label=C[:36],order_val=p,end_ts=d,yes_token=A[0],no_token=A[1],fee_rate=I,fee_exponent=H,clause_key=G,neg_risk=bool(m.get("negRisk")),question=str(m.get("question")or""),description=g))
 x=[];u=str(ev.get("id")or"")
 for v,(G,F)in enumerate(h.items()):
  F.sort(key=lambda r:r.order_val);i=[];t=43200. if a in("SURVIVAL","DEADLINE_BY")else 1e-6
  for r in F:
   if not i or(r.order_val-i[-1].order_val)>=t:i.append(r)
  if len(i)>=2:x.append(CalendarOrScalarLadderSpec(event_id=f"{u}_{v}"if v>0 else u,slug=y,title=q,ladder_kind=a,rungs=i))
 return x
def detect_cal1_monotonic_boxes(spec,best_asks,max_box_cost_net=.992):
 n=[];q=spec.rungs
 for i in range(len(q)):
  b=q[i]
  for j in range(i+1,len(q)):
   a=q[j]
   if spec.ladder_kind=="DEADLINE_BY":e,l,g,c=b.no_token,b.yes_token,"NO",f"NO[{b.label}]";f,m,h,d=a.yes_token,a.no_token,"YES",f"YES[{a.label}]"
   else:e,l,g,c=b.yes_token,b.no_token,"YES",f"YES[{b.label}]";f,m,h,d=a.no_token,a.yes_token,"NO",f"NO[{a.label}]"
   o,p=best_asks.get(e),best_asks.get(f)
   if o is None or p is None or not(.005<=o<=.995 and.005<=p<=.995):continue
   k=round(_net_unit_ask(o,b.fee_rate,b.fee_exponent)+_net_unit_ask(p,a.fee_rate,a.fee_exponent),4)
   if k<=max_box_cost_net:n.append({"mode":f"CAL1_{spec.ladder_kind}_BOX","event_id":spec.event_id,"slug":spec.slug,"title":spec.title,"ladder_kind":spec.ladder_kind,"box_cost_net":k,"close_ts":max(b.end_ts,a.end_ts),"early_leg_close_ts":min(b.end_ts,a.end_ts),"leg_a":{"token_id":e,"opp_token_id":l,"condition_id":b.condition_id,"market_id":b.market_id,"side":g,"label":c,"fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":bool(b.neg_risk),"strike":b.order_val,"end_ts":b.end_ts,"question":b.question,"description":b.description},"leg_b":{"token_id":f,"opp_token_id":m,"condition_id":a.condition_id,"market_id":a.market_id,"side":h,"label":d,"fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":bool(a.neg_risk),"strike":a.order_val,"end_ts":a.end_ts,"question":a.question,"description":a.description},"label":f"{spec.title[:40]}: {c} + {d}"})
 n.sort(key=lambda x:(float(x["box_cost_net"]),float(x["early_leg_close_ts"])));return n
def build_lp1_nfl_exact_margin_bundle(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived"):return None
 W=[m for m in(ev.get("markets")or[])if not m.get("closed")and not m.get("archived")];r=[m for m in W if str(m.get("sportsMarketType")or"").lower()=="exact_margin"];c=next((m for m in W if str(m.get("sportsMarketType")or"").lower()=="moneyline"),None)
 if len(r)!=10 or c is None:return None
 F=_parse_iso_ts(ev.get("startTime")or c.get("gameStartTime")or ev.get("endDate"))or.0;b=F+3.75*3600.
 if now_ts is not None and b<now_ts+60.:return None
 d=_parse_clob_tokens(c);g=[str(o).strip()for o in _parse_json_list(c.get("outcomes"))]
 if not d or len(g)!=2:return None
 e,f=g[0],g[1];k,v=_norm_team(e),_norm_team(f);a=[];u=False
 for m in r:
  tk=_parse_clob_tokens(m);ak=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
  if not tk or ak!=["yes","no"]:return None
  fr,fe=_extract_market_fee_rate(m);ag=str(m.get("groupItemTitle")or m.get("question")or"").strip()
  if re.search(r"exact\s+margin:\s*tie\b",ag,re.I):u=True;a.append(("TIE",0,0,m,tk,fr,fe,"Tie"));continue
  mb=_NFL_EM_BAND_RE.search(ag)
  if not mb:return None
  l=_norm_team(mb.group(1));lo=int(mb.group(2));hi=int(mb.group(3))if mb.group(3)else 999;T="A"if(l==k or l in k or k in l)else("B"if(l==v or l in v or v in l)else"")
  if not T:return None
  a.append((T,lo,hi,m,tk,fr,fe,ag.replace("Exact Margin:","").strip()))
 if not u or len(a)!=10:return None
 for E in("A","B"):
  G=sorted([(lo,hi)for wk,lo,hi,*_ in a if wk==E])
  if not G or G[0][0]!=1 or G[-1][1]!=999:return None
  for J in range(len(G)-1):
   if G[J][1]+1!=G[J+1][0]:return None
 ai=11;j=[];M,L=_extract_market_fee_rate(c);N,x=str(c.get("id")or""),str(c.get("conditionId")or"");ae=[1. if wk=="A"else(.5 if wk=="TIE"else.0)for wk,*_ in a]+[.5];af=[1. if wk=="B"else(.5 if wk=="TIE"else.0)for wk,*_ in a]+[.5];O=bool(c.get("negRisk"));j.append({"market_id":N,"condition_id":x,"token_id":d[0],"opp_token_id":d[1],"side":"ML_A","label":f"ML[{e}]","fee_rate":M,"fee_exponent":L,"neg_risk":O,"end_ts":b,"payoff_vec":ae,"strike":.0});j.append({"market_id":N,"condition_id":x,"token_id":d[1],"opp_token_id":d[0],"side":"ML_B","label":f"ML[{f}]","fee_rate":M,"fee_exponent":L,"neg_risk":O,"end_ts":b,"payoff_vec":af,"strike":.0})
 for al,(wk,lo,hi,U,p,aa,Y,P)in enumerate(a):n=bool(U.get("negRisk"));B=.0 if n else.5;A=(.0 if wk in("TIE","OTHER")else 1.)if n else.5;am=[1. if s==al else.0 for s in range(10)]+[B];ao=[1.-am[s]for s in range(10)]+[A];K,I=str(U.get("id")or""),str(U.get("conditionId")or"");j.append({"market_id":K,"condition_id":I,"token_id":p[0],"opp_token_id":p[1],"side":"YES","label":f"EM_Y[{P}]","fee_rate":aa,"fee_exponent":Y,"neg_risk":n,"end_ts":b,"payoff_vec":am,"strike":float(lo)});j.append({"market_id":K,"condition_id":I,"token_id":p[1],"opp_token_id":p[0],"side":"NO","label":f"EM_N[{P}]","fee_rate":aa,"fee_exponent":Y,"neg_risk":n,"end_ts":b,"payoff_vec":ao,"strike":float(lo)})
 for X in W:
  if str(X.get("sportsMarketType")or"").lower()!="spreads"or X.get("line")is None:continue
  ln=abs(float(X.get("line")))
  if not _is_half_hook(ln):continue
  w=_parse_clob_tokens(X);y=[str(o).strip()for o in _parse_json_list(X.get("outcomes"))];V=_SPREAD_FAV_RE.search(str(X.get("question")or X.get("groupItemTitle")or""))
  if not w or len(y)!=2 or not V:continue
  h=_norm_team(V.group(1));H=float(V.group(2));i=("A"if h==k else"B")if H<0 else("B"if h==k else"A")
  if h not in(k,v):continue
  if any(wk==i and lo<ln<hi for wk,lo,hi,*_ in a):continue
  aj=_norm_team(y[0]);ac=k if i=="A"else v;t,q=(w[0],w[1])if aj==ac else(w[1],w[0]);D=e if i=="A"else f;C=f if i=="A"else e;S=[1. if(wk==i and lo>ln)else.0 for wk,lo,hi,*_ in a]+[.5];ad=[1.-S[s]for s in range(10)]+[.5];ab,Z=_extract_market_fee_rate(X);Q,z=str(X.get("id")or""),str(X.get("conditionId")or"");R=bool(X.get("negRisk"));j.append({"market_id":Q,"condition_id":z,"token_id":t,"opp_token_id":q,"side":"SPREAD_FAV","label":f"{D}(-{ln})","fee_rate":ab,"fee_exponent":Z,"neg_risk":R,"end_ts":b,"payoff_vec":S,"strike":-ln});j.append({"market_id":Q,"condition_id":z,"token_id":q,"opp_token_id":t,"side":"SPREAD_DOG","label":f"{C}(+{ln})","fee_rate":ab,"fee_exponent":Z,"neg_risk":R,"end_ts":b,"payoff_vec":ad,"strike":ln})
 return{"event_id":str(ev.get("id")or""),"slug":str(ev.get("slug")or""),"title":str(ev.get("title")or""),"end_ts":b,"legs":j}
def detect_multisport_ml_spread_polish_middles(ev,best_asks,sport_hint="NFL",max_box_cost_net=.988):
 if ev.get("closed")or ev.get("archived")or ev.get("negRisk"):return[]
 I=str(ev.get("slug")or"").lower()
 if I.startswith("nba-"):return[]
 H=[m for m in(ev.get("markets")or[])if not m.get("closed")and not m.get("archived")]
 if len(H)<2:return[]
 w=_parse_iso_ts(ev.get("startTime")or ev.get("endDate"))or.0;E=str(ev.get("title")or I);O=str(ev.get("id")or"");j=(("FG","moneyline","spreads",3.75*3600.),("1H","first_half_moneyline","first_half_spreads",1.75*3600.),("Q1","q1_moneyline","q1_spreads",1.*3600.));F=[]
 for p,L,M,N in j:
  h=next((m for m in H if str(m.get("sportsMarketType")or"").lower()==L),None)
  if h is None:continue
  f=_parse_clob_tokens(h);a=[str(o).strip()for o in _parse_json_list(h.get("outcomes"))]
  if not f or len(a)!=2:continue
  i,t=_norm_team(a[0]),_norm_team(a[1])
  if i in("yes","no","over","under")or i==t:continue
  A,z=_extract_market_fee_rate(h);K={i:(f[0],f[1],a[0]),t:(f[1],f[0],a[1])};c=w+N
  for J in H:
   if str(J.get("sportsMarketType")or"").lower()!=M or J.get("line")is None:continue
   P=abs(float(J.get("line")))
   if P<.5 or not _is_half_hook(P):continue
   g=_parse_clob_tokens(J);b=[str(o).strip()for o in _parse_json_list(J.get("outcomes"))];G=_SPREAD_FAV_RE.search(str(J.get("question")or J.get("groupItemTitle")or""))
   if not g or len(b)!=2 or not G:continue
   e=_norm_team(G.group(1));Q=float(G.group(2))
   if e not in(i,t):continue
   n=e if Q<0 else(t if e==i else i);v=_norm_team(b[0])
   if{v,_norm_team(b[1])}!={i,t}:continue
   s=g[1]if v==n else g[0];q=g[0]if v==n else g[1];k=b[1]if v==n else b[0];d,r,l=K[n];B=best_asks.get(d);u=best_asks.get(s)
   if B is None or u is None:continue
   D,C=_extract_market_fee_rate(J);y=round(_net_unit_ask(B,A,z)+_net_unit_ask(u,D,C),4)
   if y<=max_box_cost_net:F.append({"mode":f"LP1_{sport_hint}_{p}_ML_SPREAD_MIDDLE","sport":sport_hint,"event_id":O,"slug":I,"title":E,"box_cost_net":y,"close_ts":c,"leg_a":{"token_id":d,"opp_token_id":r,"condition_id":str(h.get("conditionId")or""),"market_id":str(h.get("id")or""),"side":"ML_FAV","label":f"{p} ML[{l}]","fee_rate":A,"fee_exponent":z,"neg_risk":bool(h.get("negRisk")),"strike":.0,"end_ts":c},"leg_b":{"token_id":s,"opp_token_id":q,"condition_id":str(J.get("conditionId")or""),"market_id":str(J.get("id")or""),"side":"DOG_PLUS","label":f"{p} {k}(+{P})","fee_rate":D,"fee_exponent":C,"neg_risk":bool(J.get("negRisk")),"strike":P,"end_ts":c},"label":f"{E[:38]}: {p} ML[{l}] + {k}(+{P})"})
 F.sort(key=lambda x:float(x["box_cost_net"]));return F
@dataclass
class LiveMultiSportGame:sport:str;game_id:str;start_ts:float;state:str;completed:bool;is_halftime:bool;period:int;clock_sec:float;home_name:str;away_name:str;home_score:int;away_score:int;linescores_home:Dict[int,int]=field(default_factory=dict);linescores_away:Dict[int,int]=field(default_factory=dict)
class ScoreConfirmationTracker:
 def __init__(self):self._first_seen={}
 def observe_and_confirmed_floor(b,sport,game_id,metric_key,current_val,now_ts,min_confirm_sec,is_final=False):
  if current_val<=0:b._purge_above(sport,game_id,metric_key,0);return 0
  b._purge_above(sport,game_id,metric_id=metric_key,max_keep=current_val)
  for v in range(1,min(current_val,120)+1):
   k=(sport,game_id,metric_key,v)
   if k not in b._first_seen:b._first_seen[k]=now_ts
  if is_final:return current_val
  a=0
  for v in range(1,min(current_val,120)+1):
   c=b._first_seen.get((sport,game_id,metric_key,v),now_ts)
   if(now_ts-c)>=min_confirm_sec:a=v
  return a
 def _purge_above(a,sport,game_id,metric_id="",max_keep=0):
  b=[k for k in a._first_seen if k[0]==sport and k[1]==game_id and k[2]==metric_id and k[3]>max_keep]
  for k in b:del a._first_seen[k]
 def prune(c,now_ts,max_age_sec=21600.):
  a=float(now_ts)-float(max_age_sec);b=[k for k,d in c._first_seen.items()if d<a]
  for k in b:del c._first_seen[k]
  return len(b)
def parse_espn_multisport_scoreboard(sport,sb_json):
 i=[]
 for x in(sb_json or{}).get("events")or[]:
  h=x.get("competitions")or[]
  if not h:continue
  w=h[0];z=w.get("status")or{};f=z.get("type")or{};j=str(f.get("state")or"pre").lower()
  if j not in("in","post"):continue
  e=bool(f.get("completed"));k=str(f.get("description")or f.get("name")or"").lower();r="halftime"in k;l=int(z.get("period")or 0);d=float(z.get("clock")or.0);g=_parse_iso_ts(w.get("date")or x.get("date"))or.0;b,a="","";n,m=0,0;p={};o={}
  for s in w.get("competitors")or[]:
   B=str(s.get("homeAway")or"").lower();A=str((s.get("team")or{}).get("displayName")or(s.get("team")or{}).get("shortDisplayName")or"")
   try:y=int(float(s.get("score")or 0))
   except(Z7,Z6):y=0
   c={}
   for q,t in enumerate(s.get("linescores")or[]):
    u=int(t.get("period")or(q+1));v=t.get("value")if t.get("value")is not None else t.get("displayValue")
    try:c[u]=int(float(v))
    except(Z7,Z6):pass
   if B=="home":b,n,p=A,y,c
   else:a,m,o=A,y,c
  if b and a:i.append(LiveMultiSportGame(sport=sport,game_id=str(x.get("id")or""),start_ts=g,state=j,completed=e,is_halftime=r,period=l,clock_sec=d,home_name=b,away_name=a,home_score=n,away_score=m,linescores_home=p,linescores_away=o))
 return i
def fetch_espn_multisport_board_sync(sport,timeout=5.):
 c=ESPN_SCOREBOARD_URLS.get(sport.upper())or();a={}
 for u in c:
  try:
   d=urllib.request.Request(u,headers={"User-Agent":"DominusSportsOracle/1.0"});b=json.loads(urllib.request.urlopen(d,timeout=timeout).read().decode("utf-8"))
   for g in parse_espn_multisport_scoreboard(sport.upper(),b):a[g.game_id]=g
  except Exception:continue
 return list(a.values())
_GENERIC_CLUB_SUFFIX_TOKS=frozenset({"fc","sc","cf","ac","afc","club","de","cd","ud","fk","sk","sv","bv"});_DERBY_DISAMBIG_TOKS=frozenset({"city","united","utd","real","atletico","inter","ac","sporting","dynamo","lokomotiv","rangers","celtic"})
def _teams_match_fuzzy(pm_team,espn_team):
 p=_norm_team(pm_team);e=_norm_team(espn_team)
 if not p or not e:return False
 if p==e:return True
 g=p.split();f=e.split();a=[t for t in g if t not in _GENERIC_CLUB_SUFFIX_TOKS];b=[t for t in f if t not in _GENERIC_CLUB_SUFFIX_TOKS]
 if not a or not b:return False
 d=set(g)&_DERBY_DISAMBIG_TOKS;c=set(f)&_DERBY_DISAMBIG_TOKS
 if d and c and d.isdisjoint(c):return False
 if a==b:return True
 if set(a).issubset(set(b))and sum(len(t)for t in a)>=4:
  if len(a)==1 and c and not d:return False
  return True
 if set(b).issubset(set(a))and sum(len(t)for t in b)>=4:
  if len(b)==1 and d and not c:return False
  return True
 if a[-1]==b[-1]and len(a[-1])>=4 and a[-1]not in _DERBY_DISAMBIG_TOKS:
  if not(len(a)>=2 and len(b)>=2 and a[0]!=b[0]):return True
 return False
def evaluate_cl1_soccer_tree_clinch_locks(soccer_tree,live_soccer_board,tracker,now_ts,var_confirm_sec=210.):
 a=None;e=str(Z1(soccer_tree,"home_team",None)or Z1(soccer_tree,"home_name","")or"");d=str(Z1(soccer_tree,"away_team",None)or Z1(soccer_tree,"away_name","")or"")
 for g in live_soccer_board:
  if abs(g.start_ts-float(soccer_tree.end_ts-2.25*3600.))>8.*3600.:continue
  j=_teams_match_fuzzy(e,g.home_name)and _teams_match_fuzzy(d,g.away_name);k=_teams_match_fuzzy(e,g.away_name)and _teams_match_fuzzy(d,g.home_name)
  if j and k:continue
  if j or k:a=g;break
 if a is None:return[]
 if a.period>2:
  if 1 in a.linescores_home and 2 in a.linescores_home and 1 in a.linescores_away and 2 in a.linescores_away:f=a.linescores_home[1]+a.linescores_home[2]+a.linescores_away[1]+a.linescores_away[2]
  else:return[]
  c=True
 else:f=a.home_score+a.away_score;c=bool(a.completed and a.state=="post")
 b=tracker.observe_and_confirmed_floor("SOCCER",a.game_id,"REG_GOALS",f,now_ts,var_confirm_sec,is_final=c)
 if b<=0:return[]
 h=[]
 for i in soccer_tree.totals:
  l=float(i["line"])
  if b>=int(math.floor(l))+1:h.append({"mode":"CL1_SOCCER_POST_VAR_OVER_LOCK","sport":"SOCCER","market_id":str(i["market_id"]),"condition_id":str(i["condition_id"]),"token_id":str(i["over_token"]),"opp_token_id":str(i["under_token"]),"fee_rate":float(i["fee_rate"]),"fee_exponent":float(i.get("fee_exponent",i.get("fee_exp",1.))),"neg_risk":bool(i.get("neg_risk",False)),"side_label":"OVER","display_label":f"{soccer_tree.title[:40]} Over {l} [Goals={b} post-VAR]","p_lock":.998,"close_ts":float(soccer_tree.end_ts)})
 return h
def evaluate_cl1_multisport_corridor_clinch_locks(ms_spec,live_boards,tracker,now_ts):
 v=str(ms_spec.sport or"").upper()
 if v not in("NHL","NFL","CFB"):return[]
 x=live_boards.get(v)or[];a=None;e=False;c=float("inf");p=10800. if float(ms_spec.start_ts or.0)>.0 else(8.*3600.)
 for g in x:
  o=abs(float(g.start_ts)-float(ms_spec.start_ts))if(g.start_ts>.0 and float(ms_spec.start_ts or.0)>.0)else.0
  if g.start_ts>.0 and float(ms_spec.start_ts or.0)>.0 and o>p:continue
  if _teams_match_fuzzy(ms_spec.team_a,g.away_name)and _teams_match_fuzzy(ms_spec.team_b,g.home_name):
   if o<c:a,e,c=g,False,o
  elif _teams_match_fuzzy(ms_spec.team_a,g.home_name)and _teams_match_fuzzy(ms_spec.team_b,g.away_name):
   if o<c:a,e,c=g,True,o
 if a is None:return[]
 d=bool(a.completed and a.state=="post");s=a.home_score if e else a.away_score;t=a.away_score if e else a.home_score;k=a.linescores_home if e else a.linescores_away;l=a.linescores_away if e else a.linescores_home;h=[]
 if v=="NHL":
  j=tracker.observe_and_confirmed_floor("NHL",a.game_id,"TOT_GOALS",s+t,now_ts,min_confirm_sec=150.,is_final=d)
  for b in(ms_spec.legs_by_scope.get("FG:TOTAL")or[]):
   if b.relation=="OVER"and j>=int(math.floor(b.threshold))+1:h.append({"mode":"CL1_NHL_POST_CHALLENGE_OVER_LOCK","sport":"NHL","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.token_id,"opp_token_id":b.opp_token_id,"fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":bool(Z1(b,"neg_risk",False)),"side_label":b.side_label,"display_label":f"{ms_spec.title[:38]} {b.display_label} [Goals={j}]","p_lock":.998,"close_ts":float(ms_spec.settle_est_ts)})
  return h
 u=1 if d else 9
 for b in(ms_spec.legs_by_scope.get("FG:TOTAL")or[]):
  if b.relation=="OVER"and(s+t)>=int(math.floor(b.threshold))+u:h.append({"mode":f"CL1_{v}_SCORE_OVER_LOCK","sport":v,"market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.token_id,"opp_token_id":b.opp_token_id,"fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":bool(Z1(b,"neg_risk",False)),"side_label":b.side_label,"display_label":f"{ms_spec.title[:36]} {b.display_label} [Score={s}-{t}]","p_lock":.999 if d else.997,"close_ts":float(ms_spec.settle_est_ts)})
 for m,w in ms_spec.legs_by_scope.items():
  r=m.split(":")[0];z,A,i=None,None,False
  if r in("Q1","Q2","Q3"):
   q=int(r[1])
   if q in k and q in l:z,A=k[q],l[q];i=d or(q==1 and a.is_halftime)or(a.period>q and(a.clock_sec<=780. or a.period>=q+2))
  elif r=="1H":
   if 1 in k and 1 in l and 2 in k and 2 in l:z,A=k[1]+k[2],l[1]+l[2];i=d or a.is_halftime or a.period>=3
  if not i or z is None or A is None:continue
  if m.endswith(":TOTAL"):
   n=float(z+A)
   for b in w:
    y=(n>b.threshold)if b.relation=="OVER"else(n<b.threshold)
    if y and abs(n-b.threshold)>=.5:h.append({"mode":f"CL1_{v}_{r}_SETTLED_TOTAL_LOCK","sport":v,"market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.token_id,"opp_token_id":b.opp_token_id,"fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":bool(Z1(b,"neg_risk",False)),"side_label":b.side_label,"display_label":f"{ms_spec.title[:34]} {b.display_label} [{r}={int(n)} settled]","p_lock":.999,"close_ts":float(ms_spec.settle_est_ts)})
  elif m.endswith(":SPREAD"):
   f=float(z-A)
   for b in w:
    y=(f>b.threshold)if b.relation=="GT"else(f<b.threshold)
    if y and abs(f-b.threshold)>=.5:h.append({"mode":f"CL1_{v}_{r}_SETTLED_SPREAD_LOCK","sport":v,"market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.token_id,"opp_token_id":b.opp_token_id,"fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":bool(Z1(b,"neg_risk",False)),"side_label":b.side_label,"display_label":f"{ms_spec.title[:34]} {b.display_label} [{r} M={f:+.0f}]","p_lock":.999,"close_ts":float(ms_spec.settle_est_ts)})
 return h
@dataclass
class TennisTotalRung:market_id:str;condition_id:str;scope:str;line:float;over_token:str;under_token:str;fee_rate:float;fee_exp:float;neg_risk:bool=False
@dataclass
class TennisMatchSpec:event_id:str;slug:str;title:str;player_a:str;player_b:str;end_ts:float;totals_by_scope:Dict[str,List[TennisTotalRung]]=field(default_factory=dict);set1_a_token:Optional[str]=None;set1_b_token:Optional[str]=None;set1_resolved_winner:Optional[str]=None;set2_a_token:Optional[str]=None;set2_b_token:Optional[str]=None;set2_resolved_winner:Optional[str]=None;sets_ou25_over_token:Optional[str]=None;sets_ou25_under_token:Optional[str]=None;sets_ou25_market_id:str="";sets_ou25_condition_id:str="";sets_ou25_fee_rate:float=.05;sets_ou25_fee_exp:float=1.;sets_ou25_neg_risk:bool=False;comp_yes_token:Optional[str]=None;comp_no_token:Optional[str]=None;comp_market_id:str="";comp_condition_id:str="";comp_fee_rate:float=.05;comp_fee_exp:float=1.;comp_neg_risk:bool=False
def parse_tennis_retirement_safe_event(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived")or ev.get("negRisk"):return None
 q=str(ev.get("slug")or"").lower();n=ev.get("markets")or[]
 if not(q.startswith(("atp-","wta-"))or any(str(m.get("sportsMarketType")or"").startswith("tennis_")for m in n)):return None
 s=" ".join(str(t.get("slug")or t.get("label")or t)if isinstance(t,dict)else str(t)for t in(ev.get("tags")or[]));f=" ".join([q,str(ev.get("title")or"").lower(),str(ev.get("seriesSlug")or"").lower(),str(ev.get("category")or"").lower(),str(ev.get("description")or"").lower(),s.lower()])
 if re.search(r"\b(?:best[\s-]*of[\s-]*(?:5|five)|bo5|5[\s-]*sets|five[\s-]*sets)\b",f):return None
 e=bool(re.search(r"\b(?:wimbledon|roland[\s-]*garros|french[\s-]*open|us[\s-]*open|australian[\s-]*open|grand[\s-]*slam)\b",f));c=bool(re.search(r"\b(?:wta|women|women'?s|womens|ladies|ladies'?|doubles|mixed|junior|boys|girls|wheelchair|qualifying|qualifiers)\b",f))
 if e and not c:return None
 for m in n:
  u=str(m.get("groupItemTitle")or m.get("question")or"").lower();y=str(m.get("description")or"").lower()
  if re.search(r"\bset\s+[45]\b",u)or re.search(r"\b(?:best[\s-]*of[\s-]*(?:5|five)|bo5|5[\s-]*sets|five[\s-]*sets)\b",f"{u} {y}"):return None
  if str(m.get("sportsMarketType")or"").lower()=="tennis_set_totals"and m.get("line")is not None and float(m.get("line"))>3.:return None
 w=next((m for m in n if str(m.get("sportsMarketType")or"").lower()=="moneyline"),None)
 if w is None:return None
 g=[str(o).strip()for o in _parse_json_list(w.get("outcomes"))]
 if len(g)!=2:return None
 F,G=g[0],g[1];p,A=_norm_team(F),_norm_team(G);l=(_parse_iso_ts(ev.get("startTime")or w.get("gameStartTime")or ev.get("endDate"))or.0)+3.25*3600.
 if now_ts is not None and l<now_ts+60.:return None
 a=TennisMatchSpec(event_id=str(ev.get("id")or""),slug=q,title=str(ev.get("title")or q),player_a=F,player_b=G,end_ts=l)
 def b(cm):
  o=_parse_clob_tokens(cm);k=[_norm_team(str(x))for x in _parse_json_list(cm.get("outcomes"))];m=_parse_json_list(cm.get("outcomePrices"));H,I=None,None
  if o and len(k)==2 and{k[0],k[1]}=={p,A}:H,I=(o[0],o[1])if k[0]==p else(o[1],o[0])
  v=None
  if len(m)==2 and len(k)==2:
   try:
    r,t=float(m[0]),float(m[1])
    if cm.get("closed")or(max(r,t)>=.995 and min(r,t)<=.005):
     if r>=.995 and t<=.005:v="A"if k[0]==p else"B"
     elif t>=.995 and r<=.005:v="A"if k[1]==p else"B"
   except(Z7,Z6):pass
  return H,I,v
 for m in n:
  j=str(m.get("sportsMarketType")or"").strip().lower();z=str(m.get("groupItemTitle")or m.get("question")or"")
  if j=="tennis_first_set_winner":a.set1_a_token,a.set1_b_token,a.set1_resolved_winner=b(m);continue
  if j=="tennis_set_winner"and(str(m.get("line")or"")=="2"or"set 2"in z.lower()):a.set2_a_token,a.set2_b_token,a.set2_resolved_winner=b(m);continue
  if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
  tk=_parse_clob_tokens(m);i=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
  if not tk or len(i)!=2:continue
  D,C=_extract_market_fee_rate(m)
  if j=="tennis_completed_match"and i==["yes","no"]:a.comp_yes_token,a.comp_no_token=tk[0],tk[1];a.comp_market_id=str(m.get("id")or"");a.comp_condition_id=str(m.get("conditionId")or"");a.comp_fee_rate,a.comp_fee_exp=D,C;a.comp_neg_risk=bool(m.get("negRisk"))
  elif j=="tennis_set_totals"and m.get("line")is not None and abs(float(m.get("line"))-2.5)<1e-6:
   if i[0].startswith("over")and i[1].startswith("under"):a.sets_ou25_over_token,a.sets_ou25_under_token=tk[0],tk[1];a.sets_ou25_market_id=str(m.get("id")or"");a.sets_ou25_condition_id=str(m.get("conditionId")or"");a.sets_ou25_fee_rate,a.sets_ou25_fee_exp=D,C;a.sets_ou25_neg_risk=bool(m.get("negRisk"))
  elif j in("tennis_first_set_totals","tennis_set_games_totals","tennis_match_totals")and m.get("line")is not None:
   E=float(m.get("line"))
   if not _is_half_hook(E)or not(i[0].startswith("over")and i[1].startswith("under")):continue
   if j=="tennis_first_set_totals":B="SET1_GAMES"
   elif j=="tennis_match_totals":B="MATCH_GAMES"
   elif"set 2"in z.lower():B="SET2_GAMES"
   elif"set 3"in z.lower():B="SET3_GAMES"
   else:continue
   a.totals_by_scope.setdefault(B,[]).append(TennisTotalRung(market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),scope=B,line=E,over_token=tk[0],under_token=tk[1],fee_rate=D,fee_exp=C,neg_risk=bool(m.get("negRisk"))))
 for k in a.totals_by_scope:a.totals_by_scope[k].sort(key=lambda r:r.line)
 h=any(len(v)>=2 for v in a.totals_by_scope.values());d=bool(a.sets_ou25_over_token and a.comp_no_token)
 if not(h or d):return None
 return a
def evaluate_ten1_tennis_opportunities(spec,books_by_token,best_asks,max_box_cost_net=.988):
 c=[]
 for e,d in spec.totals_by_scope.items():
  for i in range(len(d)):
   b=d[i];g=best_asks.get(b.over_token)
   if g is None or not(.01<=g<=.99):continue
   for j in range(i+1,len(d)):
    a=d[j]
    if a.line<=b.line+.1:continue
    f=best_asks.get(a.under_token)
    if f is None or not(.01<=f<=.99):continue
    k=round(_net_unit_ask(g,b.fee_rate,b.fee_exp)+_net_unit_ask(f,a.fee_rate,a.fee_exp),4)
    if k<=max_box_cost_net:c.append({"mode":f"TEN1_{e}_CORRIDOR","event_id":spec.event_id,"slug":spec.slug,"title":spec.title,"box_cost_net":k,"close_ts":spec.end_ts,"leg_a":{"token_id":b.over_token,"opp_token_id":b.under_token,"condition_id":b.condition_id,"market_id":b.market_id,"side":"OVER","label":f"{e} O{b.line}","fee_rate":b.fee_rate,"fee_exponent":b.fee_exp,"neg_risk":bool(b.neg_risk),"strike":b.line,"end_ts":spec.end_ts},"leg_b":{"token_id":a.under_token,"opp_token_id":a.over_token,"condition_id":a.condition_id,"market_id":a.market_id,"side":"UNDER","label":f"{e} U{a.line}","fee_rate":a.fee_rate,"fee_exponent":a.fee_exp,"neg_risk":bool(a.neg_risk),"strike":a.line,"end_ts":spec.end_ts},"label":f"{spec.title[:36]}: {e} O{b.line} + U{a.line}"})
 n=_infer_live_map_winner(spec.set1_resolved_winner,spec.set1_a_token,spec.set1_b_token,books_by_token);o=_infer_live_map_winner(spec.set2_resolved_winner,spec.set2_a_token,spec.set2_b_token,books_by_token)
 if n in("A","B")and o in("A","B")and n!=o and spec.sets_ou25_over_token and spec.comp_no_token:
  h=best_asks.get(spec.sets_ou25_over_token);l=best_asks.get(spec.comp_no_token)
  if h is not None and l is not None:
   m=round(_net_unit_ask(h,spec.sets_ou25_fee_rate,spec.sets_ou25_fee_exp)+_net_unit_ask(l,spec.comp_fee_rate,spec.comp_fee_exp),4)
   if m<=max_box_cost_net:c.append({"mode":"TEN1_1_1_RETIREMENT_HEDGED_BOX","event_id":spec.event_id,"slug":spec.slug,"title":spec.title,"box_cost_net":m,"close_ts":spec.end_ts,"leg_a":{"token_id":spec.sets_ou25_over_token,"opp_token_id":spec.sets_ou25_under_token or"","condition_id":spec.sets_ou25_condition_id,"market_id":spec.sets_ou25_market_id,"side":"OVER_2.5","label":"Sets O2.5 [1-1]","fee_rate":spec.sets_ou25_fee_rate,"fee_exponent":spec.sets_ou25_fee_exp,"neg_risk":bool(spec.sets_ou25_neg_risk),"strike":2.5,"end_ts":spec.end_ts},"leg_b":{"token_id":spec.comp_no_token,"opp_token_id":spec.comp_yes_token or"","condition_id":spec.comp_condition_id,"market_id":spec.comp_market_id,"side":"NO_COMP","label":"NO[Completed Match]","fee_rate":spec.comp_fee_rate,"fee_exponent":spec.comp_fee_exp,"neg_risk":bool(spec.comp_neg_risk),"strike":.0,"end_ts":spec.end_ts},"label":f"{spec.title[:36]}: Sets O2.5 + NO[Completed] [1-1 Split]"})
 c.sort(key=lambda x:float(x["box_cost_net"]));return c
# ======================================================================================
# [15/16] MODULE: src/polymarket_research/riskless_frontier_v4_engine.py
# PURPOSE: Riskless Frontier v4 Evergreen Engine (AFF1 Subperiod Collapse, SOC2 83-State Lattice, NFL_PRP1 Locks, SUM1 Frechet Triangles, CRY_INC1 Binance Inclusion, MKR_LOCK1)
# ======================================================================================

Z0=isinstance;Z6=ValueError
import json;import math;import re;import urllib.request;from dataclasses import dataclass,field;from datetime import datetime,timezone;from typing import Any,Dict,List,Mapping,Optional,Tuple;from zoneinfo import ZoneInfo;from src.polymarket_research.barrier_onetouch_svi_engine import(BarrierRungSpec,parse_barrier_direction,parse_hit_event,parse_strike_from_text);from src.polymarket_research.riskless_frontier_v2_engine import(NegRiskConvertSlateSpec,_is_half_hook,canon_player_name,detect_nr2_convert_no_subset_arbs,find_state_matrix_dominance_boxes);from src.polymarket_research.riskless_frontier_v3_engine import(LiveMultiSportGame,NbaSubperiodMarketSpec,ScoreConfirmationTracker,_teams_match_fuzzy,parse_nba_subperiod_and_ext_props);from src.polymarket_research.tradfi_sports_zero_fee_engine import(_SPREAD_FAV_RE,_extract_market_fee_rate,_net_unit_ask,_norm_team,_parse_clob_tokens,_parse_iso_ts);from src.polymarket_research.uma_nba_endgame_engine import(_canon_nba_team,_parse_json_list);FRONTIER_V4_GRAD8_SLEEVES=("AFF1_FROZEN_SUBPERIOD_COLLAPSE","SOC2_EXACT_SCORE_2D_LATTICE","NFL_PRP1_MILESTONE_AND_MAX_LOCKS","SUM1_FRECHET_SUM_TRIANGLES","CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER");ESPN_NFL_SUMMARY_URL="https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={game_id}"
@dataclass
class FirstPassageMarketSpec:event_id:str;market_id:str;condition_id:str;kind:str;target_pts:int;away_token:str;home_token:str;away_label:str;home_label:str;fee_rate:float;fee_exponent:float;settle_est_ts:float;neg_risk:bool=False
@dataclass
class AffineGameBundle:
 sport:str;event_id:str;slug:str;title:str;tipoff_ts:float;settle_est_ts:float;away_team:str;home_team:str;markets:List[NbaSubperiodMarketSpec]=field(default_factory=list);overtime_yes_leg:Optional[Dict[str,Any]]=None;first_passage_markets:List[FirstPassageMarketSpec]=field(default_factory=list)
 @property
 def start_ts(self):return self.tipoff_ts
class SubperiodFreezeTracker:
 def __init__(a):a._frozen_since={};a._race_latched={}
 def confirm_frozen_pair(c,sport,game_id,scope_key,away_pts,home_pts,period_ended,now_ts,freeze_confirm_sec=45.,instant_settled=False):
  d=(sport.upper(),str(game_id),scope_key)
  if not period_ended:c._frozen_since.pop(d,None);return None
  a=(int(away_pts),int(home_pts));b=c._frozen_since.get(d)
  if b is None or b[0]!=a:
   c._frozen_since[d]=(a,float(now_ts))
   if instant_settled or freeze_confirm_sec<=.0:return a
   return None
  if instant_settled or(float(now_ts)-b[1])>=freeze_confirm_sec:return a
  return None
 def observe_and_confirm_race_winner(d,sport,game_id,target_pts,away_score,home_score,now_ts,buffer_pts=3,confirm_sec=45.,is_final=False):
  f=(sport.upper(),str(game_id),int(target_pts));c=d._race_latched.get(f);a=int(target_pts)+(0 if is_final else int(buffer_pts))
  if c is not None:
   e,i=c;h=away_score if e=="AWAY"else home_score;g=home_score if e=="AWAY"else away_score
   if h<a:d._race_latched.pop(f,None);return None
   b=float(now_ts)-i
   if not is_final and b<confirm_sec and g>=int(target_pts):d._race_latched.pop(f,None);return None
   if is_final or b>=confirm_sec:return e
   return None
  if away_score>=a and home_score<int(target_pts):d._race_latched[f]=("AWAY",float(now_ts));return"AWAY"if(is_final or confirm_sec<=.0)else None
  if home_score>=a and away_score<int(target_pts):d._race_latched[f]=("HOME",float(now_ts));return"HOME"if(is_final or confirm_sec<=.0)else None
  return None
 def prune(d,now_ts,max_age_sec=21600.):
  a=float(now_ts)-float(max_age_sec);b=[k for k,(_,t0)in d._frozen_since.items()if t0<a]
  for k in b:del d._frozen_since[k]
  c=[k for k,(_,t0)in d._race_latched.items()if t0<a]
  for k in c:del d._race_latched[k]
  return len(b)+len(c)
_AFFINE_SMT_MAP={"totals":("FG","TOTAL"),"spreads":("FG","SPREAD"),"moneyline":("FG","ML"),"first_half_totals":("1H","TOTAL"),"first_half_spreads":("1H","SPREAD"),"first_half_moneyline":("1H","ML"),"q1_totals":("Q1","TOTAL"),"q2_totals":("Q2","TOTAL"),"q3_totals":("Q3","TOTAL"),"q4_totals":("Q4","TOTAL"),"q1_spreads":("Q1","SPREAD"),"q2_spreads":("Q2","SPREAD"),"q3_spreads":("Q3","SPREAD"),"q4_spreads":("Q4","SPREAD"),"team_totals":("FG","TEAM_TOTAL"),"first_half_team_totals":("1H","TEAM_TOTAL"),"second_half_team_totals":("2H","TEAM_TOTAL")};_RACE_PTS_RE=re.compile(r"race\s+to\s+(\d+)\s+points",re.IGNORECASE)
def _canon_sport_team(sport,raw):return _canon_nba_team(raw)if sport.upper()=="NBA"else _norm_team(raw)
def parse_affine_game_bundle(events,now_ts=None):
 p={}
 for Z in events or[]:
  if not Z0(Z,dict)or Z.get("closed")or Z.get("archived"):continue
  O=str(Z.get("slug")or"").lower()
  if not O.startswith(("nba-","nfl-","cfb-")):continue
  if any(O.endswith(s)for s in("-exact-margin","-player-props","-halftime-result")):continue
  g=re.sub(r"-more-markets$","",O);p.setdefault(g,[]).append(Z)
 E=[]
 for g,y in p.items():
  f="NBA"if g.startswith("nba-")else("NFL"if g.startswith("nfl-")else"CFB");k=next((e for e in y if str(e.get("slug")or"").lower()==g),y[0]);N=re.sub(r"\s*-\s*More Markets\s*$","",str(k.get("title")or""),flags=re.I).strip();B=re.split(r"\s+(?:vs\.?|@)\s+",N,maxsplit=1,flags=re.IGNORECASE)
  if len(B)!=2:continue
  a=_canon_sport_team(f,B[0]);h=_canon_sport_team(f,B[1])
  if not a or not h or a==h:continue
  n=_parse_iso_ts(k.get("startTime")or k.get("gameStartTime")or k.get("endDate"))or.0
  if n<=.0 or(now_ts is not None and n<now_ts-8.*3600.):continue
  x=n+(3.25 if f=="NBA"else 3.75)*3600.;A=str(k.get("id")or"");c=[];u=None;z=[];w=set()
  for Z in y:
   for m in Z.get("markets")or[]:
    H=str(m.get("id")or"")
    if not H or H in w or m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
    w.add(H);i=_parse_clob_tokens(m);b=[str(o).strip()for o in _parse_json_list(m.get("outcomes"))]
    if not i or len(b)!=2:continue
    fr,fe=_extract_market_fee_rate(m);Q=str(m.get("sportsMarketType")or"").strip().lower();C=str(m.get("groupItemTitle")or m.get("question")or"").strip();j=str(m.get("question")or C).strip();P=str(m.get("conditionId")or"");nr=bool(m.get("negRisk"))
    if Q=="basketball_game_overtime"or("overtime"in j.lower()and[o.lower()for o in b]==["yes","no"]):
     if re.search(r"\b(?:double|triple|2\+|3\+|first\s+half|1h|2h)\b",j,re.IGNORECASE):continue
     u={"market_id":H,"condition_id":P,"token_id":i[0],"opp_token_id":i[1],"side":"YES","label":"YES[Overtime]","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":x,"strike":.5};continue
    if Q in("basketball_team_to_score_first","basketball_game_race_to_points"):
     if re.search(r"\b(?:1q|2q|3q|4q|q1|q2|q3|q4|quarter|half|1h|2h)\b",f"{j} {C}",re.IGNORECASE):continue
     X,c1=_canon_sport_team(f,b[0]),_canon_sport_team(f,b[1])
     if{X,c1}=={a,h}:
      ab=1;aa="FIRST_SCORE"
      if Q=="basketball_game_race_to_points":
       W=_RACE_PTS_RE.search(j)
       if not W:continue
       ab=int(W.group(1));aa="RACE_TO_X"
      if X==a:T,V,S,U=i[0],i[1],b[0],b[1]
      else:T,V,S,U=i[1],i[0],b[1],b[0]
      z.append(FirstPassageMarketSpec(event_id=A,market_id=H,condition_id=P,kind=aa,target_pts=ab,away_token=T,home_token=V,away_label=S,home_label=U,fee_rate=fr,fee_exponent=fe,settle_est_ts=n+.85*3600.,neg_risk=nr))
     continue
    if Q not in _AFFINE_SMT_MAP:continue
    d,G=_AFFINE_SMT_MAP[Q]
    if d=="FG"and re.search(r"\b(?:first[\s_-]+half|second[\s_-]+half|1st[\s_-]+half|2nd[\s_-]+half|halftime|half-time|1h|2h|1q|2q|3q|4q|q1|q2|q3|q4|(?:first|second|third|fourth|1st|2nd|3rd|4th)[\s_-]+quarter)\b",f"{j} {C}",re.IGNORECASE):continue
    Y={"Q1":.75,"Q2":1.35,"1H":1.35,"Q3":2.15}.get(d,3.25 if f=="NBA"else 3.75)*3600.;r=n+Y
    if G=="ML":
     X,c1=_canon_sport_team(f,b[0]),_canon_sport_team(f,b[1])
     if{X,c1}=={a,h}:c.append(NbaSubperiodMarketSpec(A,H,P,d,"ML",.0,X,i[0],i[1],b[0],b[1],fr,r,C or f"{d} ML",nr,fe))
    elif G=="SPREAD":
     q=m.get("line")
     if q is None:continue
     try:R=abs(float(q))
     except(TypeError,Z6):continue
     if not _is_half_hook(R):continue
     X,c1=_canon_sport_team(f,b[0]),_canon_sport_team(f,b[1])
     if{X,c1}!={a,h}:continue
     K=_SPREAD_FAV_RE.search(j);l=None
     if K:
      D=_canon_sport_team(f,K.group(1));ag=float(K.group(2))
      if D in(a,h):l=D if ag<0 else(h if D==a else a)
     if l is None:continue
     if X==l:M,L,J,I=i[0],i[1],b[0],b[1]
     else:M,L,J,I=i[1],i[0],b[1],b[0]
     c.append(NbaSubperiodMarketSpec(A,H,P,d,"SPREAD",R,l,M,L,J,I,fr,r,f"{d} {J}(-{R})/{I}(+{R})",nr,fe))
    elif G in("TOTAL","TEAM_TOTAL"):
     q=m.get("line")
     if q is None:continue
     try:R=float(q)
     except(TypeError,Z6):continue
     if R<=.0 or not _is_half_hook(R):continue
     if not(b[0].lower().startswith("over")and b[1].lower().startswith("under")):continue
     t=str(m.get("description")or"").lower()
     if d in("FG","2H")and("overtime is not included"in t or"excludes overtime"in t):continue
     F=None
     if G=="TEAM_TOTAL":
      v=j.split("O/U")[0];ca=a in _canon_sport_team(f,v)or _norm_team(B[0])in _norm_team(v);ch=h in _canon_sport_team(f,v)or _norm_team(B[1])in _norm_team(v)
      if ca==ch:continue
      F=a if ca else h
     c.append(NbaSubperiodMarketSpec(A,H,P,d,G,R,F,i[0],i[1],"Over","Under",fr,r,C or f"{d} O/U {R}",nr,fe))
  if c or z:E.append(AffineGameBundle(sport=f,event_id=A,slug=g,title=N,tipoff_ts=n,settle_est_ts=x,away_team=a,home_team=h,markets=c,overtime_yes_leg=u,first_passage_markets=z))
 return E
def _leg_dict_from_subspec(sm,is_tok0,label_override=None):return{"token_id":sm.tok_0 if is_tok0 else sm.tok_1,"opp_token_id":sm.tok_1 if is_tok0 else sm.tok_0,"condition_id":sm.condition_id,"market_id":sm.market_id,"side":sm.out_0.upper()if is_tok0 else sm.out_1.upper(),"label":label_override or f"{sm.display_title}:{sm.out_0 if is_tok0 else sm.out_1}","fee_rate":sm.fee_rate,"fee_exponent":sm.fee_exponent,"neg_risk":bool(sm.neg_risk),"strike":float(sm.line or.0),"end_ts":sm.settle_est_ts}
def _spread_signed_legs(sm,away_team):
 a=float(sm.line or.0)
 if a<=.0:return[]
 if sm.team_side==away_team:return[("GT",+a,_leg_dict_from_subspec(sm,True,f"{sm.period_scope} {sm.out_0}(-{a})")),("LT",+a,_leg_dict_from_subspec(sm,False,f"{sm.period_scope} {sm.out_1}(+{a})"))]
 return[("LT",-a,_leg_dict_from_subspec(sm,True,f"{sm.period_scope} {sm.out_0}(-{a})")),("GT",-a,_leg_dict_from_subspec(sm,False,f"{sm.period_scope} {sm.out_1}(+{a})"))]
def evaluate_aff1_frozen_subperiod_opportunities(bundle,live_summary,best_asks,freeze_tracker,now_ts,espn_game_id="",freeze_confirm_sec=45.,max_2leg_cost_net=.992,max_3leg_cost_net=.99):
 h=[];e=[];d=[];ab=str(live_summary.get("state")or"pre").lower()
 if ab not in("in","post"):return{"two_leg_boxes":h,"three_leg_boxes":e,"single_leg_locks":d}
 c=bool(live_summary.get("completed")and ab=="post");w=bool(live_summary.get("is_halftime"));f=int(live_summary.get("period")or 0);F=int(live_summary.get("away_score")or 0);H=int(live_summary.get("home_score")or 0);i=(live_summary.get("linescores")or{}).get("away")or{};j=(live_summary.get("linescores")or{}).get("home")or{};S=espn_game_id or bundle.event_id
 def g(mode,lg_a,lg_b,middle_width,desc):
  if lg_a["market_id"]==lg_b["market_id"]:return
  q=best_asks.get(lg_a["token_id"]);x=best_asks.get(lg_b["token_id"])
  if q is None or x is None or not(.005<=q<=.99 and.005<=x<=.99):return
  m=round(_net_unit_ask(float(q),lg_a["fee_rate"],lg_a["fee_exponent"])+_net_unit_ask(float(x),lg_b["fee_rate"],lg_b["fee_exponent"]),4)
  if m<=max_2leg_cost_net:h.append({"mode":mode,"sport":bundle.sport,"event_id":bundle.event_id,"slug":bundle.slug,"title":bundle.title,"box_cost_gross":round(float(q)+float(x),4),"box_cost_net":m,"middle_width":round(float(middle_width),1),"close_ts":max(float(lg_a["end_ts"]),float(lg_b["end_ts"])),"leg_a":lg_a,"leg_b":lg_b,"label":f"{bundle.title}: {desc}"})
 X=(1 in i and 1 in j)and(c or w or f>=2);u=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"Q1",int(i.get(1,0)),int(j.get(1,0)),period_ended=X,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=(c or w or f>=3))
 if u is not None and not w and f<=2 and not c:
  al,an=u;af=float(al+an);ad=float(al-an);ar=[m for m in bundle.markets if m.period_scope=="1H"and m.kind=="TOTAL"and m.line is not None];at=[m for m in bundle.markets if m.period_scope=="Q2"and m.kind=="TOTAL"and m.line is not None]
  for m1 in ar:
   U=float(m1.line);y=U-af
   for m2 in at:
    B=float(m2.line)
    if y<=B+1e-9:g("AFF1_POST_Q1_1H_VS_Q2_TOTAL",_leg_dict_from_subspec(m1,True,f"1H O{U:g}"),_leg_dict_from_subspec(m2,False,f"Q2 U{B:g}"),B-y,f"1H O{U:g} + Q2 U{B:g} (Q1={int(af)} frozen)")
    if B<=y+1e-9:g("AFF1_POST_Q1_1H_VS_Q2_TOTAL",_leg_dict_from_subspec(m1,False,f"1H U{U:g}"),_leg_dict_from_subspec(m2,True,f"Q2 O{B:g}"),y-B,f"1H U{U:g} + Q2 O{B:g} (Q1={int(af)} frozen)")
  ap=[x for m in bundle.markets if m.period_scope=="1H"and m.kind=="SPREAD"for x in _spread_signed_legs(m,bundle.away_team)];aq=[x for m in bundle.markets if m.period_scope=="Q2"and m.kind=="SPREAD"for x in _spread_signed_legs(m,bundle.away_team)]
  for au,az,ai in ap:
   E=az-ad
   for av,ak,aj in aq:
    if au=="GT"and av=="LT"and E<=ak+1e-9:g("AFF1_POST_Q1_1H_VS_Q2_SPREAD",ai,aj,ak-E,f"{ai['label']} + {aj['label']} (mQ1={ad:+.0f})")
    elif au=="LT"and av=="GT"and ak<=E+1e-9:g("AFF1_POST_Q1_1H_VS_Q2_SPREAD",ai,aj,E-ak,f"{ai['label']} + {aj['label']} (mQ1={ad:+.0f})")
 if bundle.sport=="NBA":
  W=(1 in i and 2 in i and 1 in j and 2 in j)and(c or w or f>=3);G=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"1H",int(i.get(1,0))+int(i.get(2,0)),int(j.get(1,0))+int(j.get(2,0)),period_ended=W,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=(c or f>=4))
  if G is not None and not c:
   P={bundle.away_team:float(G[0]),bundle.home_team:float(G[1])}
   for tm,Q in P.items():
    ag=[m for m in bundle.markets if m.period_scope=="FG"and m.kind=="TEAM_TOTAL"and m.team_side==tm and m.line is not None];ah=[m for m in bundle.markets if m.period_scope=="2H"and m.kind=="TEAM_TOTAL"and m.team_side==tm and m.line is not None]
    for K in ag:
     v=float(K.line);R=v-Q
     for ac in ah:
      A=float(ac.line)
      if R<=A+1e-9:g("AFF1_HT_TEAM_TOTAL_FG_VS_2H",_leg_dict_from_subspec(K,True,f"FG {tm.title()} O{v:g}"),_leg_dict_from_subspec(ac,False,f"2H {tm.title()} U{A:g}"),A-R,f"{tm.title()} FG O{v:g} + 2H U{A:g} (1H={int(Q)})")
      if A<=R+1e-9:g("AFF1_HT_TEAM_TOTAL_FG_VS_2H",_leg_dict_from_subspec(K,False,f"FG {tm.title()} U{v:g}"),_leg_dict_from_subspec(ac,True,f"2H {tm.title()} O{A:g}"),R-A,f"{tm.title()} FG U{v:g} + 2H O{A:g} (1H={int(Q)})")
 if bundle.sport=="NBA":
  Y=all(q in i and q in j for q in(1,2,3))and(c or f>=4);I=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"Q1_Q3",int(i.get(1,0))+int(i.get(2,0))+int(i.get(3,0)),int(j.get(1,0))+int(j.get(2,0))+int(j.get(3,0)),period_ended=Y,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=c)
  if I is not None and not c and f==4:
   V=float(I[0]+I[1]);Z=[m for m in bundle.markets if m.period_scope=="FG"and m.kind=="TOTAL"and m.line is not None];aa=[m for m in bundle.markets if m.period_scope=="Q4"and m.kind=="TOTAL"and m.line is not None];l=bundle.overtime_yes_leg;J=best_asks.get(l["token_id"])if l is not None else None;am=_net_unit_ask(float(J),l["fee_rate"],l["fee_exponent"])if(l and J is not None)else None
   for K in Z:
    v=float(K.line);D=v-V
    for ae in aa:
     C=float(ae.line)
     if D<=C+1e-9:g("AFF1_POST_Q3_FG_OVER_4Q_UNDER",_leg_dict_from_subspec(K,True,f"FG O{v:g}"),_leg_dict_from_subspec(ae,False,f"4Q U{C:g}"),C-D,f"FG O{v:g} + 4Q U{C:g} (Q1..3={int(V)})")
     if C<=D+1e-9 and l is not None and J is not None and am is not None:
      t=_leg_dict_from_subspec(K,False,f"FG U{v:g}");s=_leg_dict_from_subspec(ae,True,f"4Q O{C:g}");pu=best_asks.get(t["token_id"]);po=best_asks.get(s["token_id"])
      if(pu is not None and po is not None and.005<=float(pu)<=.99 and.005<=float(po)<=.99 and.005<=float(J)<=.99):
       c3=round(_net_unit_ask(float(pu),t["fee_rate"],t["fee_exponent"])+_net_unit_ask(float(po),s["fee_rate"],s["fee_exponent"])+am,4)
       if c3<=max_3leg_cost_net:e.append({"mode":"AFF1_POST_Q3_OT_IMMUNIZED_3LEG","sport":bundle.sport,"event_id":bundle.event_id,"slug":bundle.slug,"title":bundle.title,"n_legs":3,"box_cost_gross":round(float(pu)+float(po)+float(J),4),"box_cost_net":c3,"middle_width":round(D-C,1),"close_ts":max(t["end_ts"],s["end_ts"],l["end_ts"]),"legs":[t,s,l],"label":f"{bundle.title}: FG U{v:g} + 4Q O{C:g} + YES[OT] (Q1..3={int(V)})"})
 for T in bundle.first_passage_markets:
  ay=2 if T.kind=="FIRST_SCORE"else 3;M=freeze_tracker.observe_and_confirm_race_winner(bundle.sport,S,T.target_pts,F,H,now_ts=now_ts,buffer_pts=ay,confirm_sec=freeze_confirm_sec,is_final=c)
  if M in("AWAY","HOME"):z=M=="AWAY";d.append({"mode":f"AFF1_{T.kind}_LOCK","sport":bundle.sport,"event_id":bundle.event_id,"market_id":T.market_id,"condition_id":T.condition_id,"token_id":T.away_token if z else T.home_token,"opp_token_id":T.home_token if z else T.away_token,"side_label":T.away_label if z else T.home_label,"display_label":(f"{bundle.title} {'First Score'if T.kind=='FIRST_SCORE'else f'Race to {T.target_pts}'}: {T.away_label if z else T.home_label} [{F}-{H}]"),"fee_rate":T.fee_rate,"fee_exponent":T.fee_exponent,"neg_risk":T.neg_risk,"p_lock":.998,"close_ts":T.settle_est_ts})
 k={str(x["market_id"])for x in d}
 def a(scope,abs_diff):
  if not(w and not c and f<3 and scope in("Q2","1H")and abs_diff<3.49):return False
  m="Q2_ONLY"if scope=="Q2"else"1H_LOCK";q=freeze_tracker._frozen_since.get((bundle.sport.upper(),str(S),m))
  if q is None:return True
  return(float(now_ts)-float(q[1]))<480.
 def b(scope,a_pts,h_pts):
  aB=float(a_pts+h_pts);aC=float(a_pts-h_pts);aG="AFF1_FINAL_SUBPERIOD_LOCK"if c else f"AFF1_{scope}_SETTLED_LOCK"
  for sm in bundle.markets:
   if sm.period_scope!=scope or sm.line is None or sm.market_id in k:continue
   ln=float(sm.line);ao=None;x=None;q=None;aw=""
   if sm.kind=="TOTAL"and abs(aB-ln)>=.49:
    if a(scope,abs(aB-ln)):continue
    m=aB>ln;ao=sm.tok_0 if m else sm.tok_1;x=sm.tok_1 if m else sm.tok_0;q=sm.out_0 if m else sm.out_1;aw=f"{scope} Total={int(aB)} vs {ln:g}"
   elif sm.kind=="TEAM_TOTAL"and sm.team_side in(bundle.away_team,bundle.home_team):
    aD=float(a_pts if sm.team_side==bundle.away_team else h_pts)
    if abs(aD-ln)>=.49:
     if a(scope,abs(aD-ln)):continue
     m=aD>ln;ao=sm.tok_0 if m else sm.tok_1;x=sm.tok_1 if m else sm.tok_0;q=sm.out_0 if m else sm.out_1;aw=f"{scope} {sm.team_side.title()}={int(aD)} vs {ln:g}"
   elif sm.kind=="SPREAD":
    aA=_spread_signed_legs(sm,bundle.away_team)
    if len(aA)==2 and abs(aC-float(aA[0][1]))>=.49:
     if a(scope,abs(aC-float(aA[0][1]))):continue
     for aH,aF,aE in aA:
      if(aH=="GT"and aC>aF)or(aH=="LT"and aC<aF):ao=str(aE["token_id"]);x=str(aE["opp_token_id"]);q=str(aE["label"]);aw=f"{scope} Margin={a_pts}-{h_pts} ({aC:+.0f} vs {aF:+.1f})";break
   if ao and x and q:k.add(sm.market_id);d.append({"mode":aG,"sport":bundle.sport,"event_id":bundle.event_id,"market_id":sm.market_id,"condition_id":sm.condition_id,"token_id":ao,"opp_token_id":x,"side_label":q,"display_label":f"{bundle.title} {sm.display_title} -> {q} [{aw}]","fee_rate":sm.fee_rate,"fee_exponent":sm.fee_exponent,"neg_risk":bool(sm.neg_risk),"p_lock":1.,"close_ts":sm.settle_est_ts})
 if u is not None:b("Q1",int(u[0]),int(u[1]))
 N=(2 in i and 2 in j)and(c or w or f>=3);p=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"Q2_ONLY",int(i.get(2,0)),int(j.get(2,0)),period_ended=N,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=(c or f>=4))
 if p is not None:b("Q2",int(p[0]),int(p[1]))
 L=(1 in i and 2 in i and 1 in j and 2 in j)and(c or w or f>=3);o=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"1H_LOCK",int(i.get(1,0))+int(i.get(2,0)),int(j.get(1,0))+int(j.get(2,0)),period_ended=L,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=(c or f>=4))
 if o is not None:b("1H",int(o[0]),int(o[1]))
 O=(3 in i and 3 in j)and(c or f>=4);r=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"Q3_ONLY",int(i.get(3,0)),int(j.get(3,0)),period_ended=O,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=c)
 if r is not None:b("Q3",int(r[0]),int(r[1]))
 if c:
  n=freeze_tracker.confirm_frozen_pair(bundle.sport,S,"FINAL_FG",F,H,period_ended=True,now_ts=now_ts,freeze_confirm_sec=freeze_confirm_sec,instant_settled=False)
  if n is not None:b("FG",int(n[0]),int(n[1]))
 h.sort(key=lambda x:float(x["box_cost_net"]));e.sort(key=lambda x:float(x["box_cost_net"]));return{"two_leg_boxes":h,"three_leg_boxes":e,"single_leg_locks":d}
SOC2_GRID_MAX=8;SOC2_PLAYED_STATES=[(h,a)for h in range(SOC2_GRID_MAX+1)for a in range(SOC2_GRID_MAX+1)];SOC2_NUM_STATES=len(SOC2_PLAYED_STATES)+2;_EXACT_SCORE_ITEM_RE=re.compile(r"(\d+)\s*[-–:]\s*(\d+)");_SOC_ADV_VETO_RE=re.compile(r"(\badvance\b|\bqualify\b|\blift the trophy\b|\bincluding extra time\b|\bpenalties\b)",re.IGNORECASE);_SOC_CORNER_INCOMP_1H_RE=re.compile(r"(?:incomplete\s+(?:first|1st)\s+half|before\s+(?:the\s+)?(?:first|1st)\s+half\s+(?:is\s+)?(?:complet|finish))[^.]{0,120}(?:50[\s/\-]*50|0\.50)",re.IGNORECASE);_SOC_SUBPERIOD_OR_PROP_VETO_RE=re.compile(r"(\bfirst[\s_-]+half\b|\bsecond[\s_-]+half\b|\b1st[\s_-]+half\b|\b2nd[\s_-]+half\b" r"|\bhalftime\b|\bhalf-time\b|\beach[\s_-]+half\b|\bboth[\s_-]+halves\b" r"|\b1h\b|\b2h\b|\bteam[\s_-]+totals?\b|\bcorners?\b|\bcards?\b|\bshots?\b|\boffsides?\b)",re.IGNORECASE)
@dataclass
class SoccerExactScoreLattice:game_key:str;game_id:str;title:str;end_ts:float;home_team:str;away_team:str;exact_event_id:str;exact_slug:str;exact_neg_risk_market_id:str;is_closed_37_slate:bool;score_brackets:Dict[Tuple[int,int],Dict[str,Any]];any_other_bracket:Optional[Dict[str,Any]];convert_spec:Optional[NegRiskConvertSlateSpec];matrix_legs:List[Dict[str,Any]]=field(default_factory=list)
def _extract_soccer_slug_match_key(slug):
 s=re.sub(r"-(more-markets|exact-score|halftime-result|second-half-result|first-to-score)$","",slug.lower().strip())
 if re.search(r"-20\d{2}-\d{2}-\d{2}$",s):return s
 return None
def link_and_parse_soc2_exact_score_lattices(events,now_ts=None):
 Z={};C={}
 for ev in events or[]:
  if not Z0(ev,dict)or ev.get("closed")or ev.get("archived"):continue
  sl=str(ev.get("slug")or"").lower();ar=str(ev.get("gameId")or"").strip();O=_extract_soccer_slug_match_key(sl)
  if ar and O:C[O]=ar
 for ev in events or[]:
  if not Z0(ev,dict)or ev.get("closed")or ev.get("archived"):continue
  sl=str(ev.get("slug")or"").lower();ar=str(ev.get("gameId")or"").strip();O=_extract_soccer_slug_match_key(sl);aH=ar or(C.get(O)if O else None)or O
  if aH:Z.setdefault(aH,[]).append(ev)
 N={}
 for al,K in Z.items():
  d=next((e for e in K if str(e.get("slug")or"").lower().endswith("-exact-score")),None)
  if d is None:continue
  D=next((e for e in K if e.get("negRisk")and len(e.get("markets")or[])==3 and not str(e.get("slug")or"").lower().endswith(("-halftime-result","-second-half-result","-first-to-score","-exact-score"))),None);S=next((e for e in K if str(e.get("slug")or"").lower().endswith("-more-markets")),None);B=re.sub(r"\s*-\s*Exact Score\s*$","",str(d.get("title")or""),flags=re.I).strip();L=re.split(r"\s+vs\.?\s+",B,maxsplit=1,flags=re.IGNORECASE)
  if len(L)!=2:continue
  n,q=L[0].strip(),L[1].strip();z,y=_norm_team(n),_norm_team(q)
  if not z or not y or z==y:continue
  j=_parse_iso_ts((D or d).get("startTime")or d.get("gameStartTime")or d.get("endDate"))or.0
  if j<=.0 or(now_ts is not None and j<now_ts-4.*3600.):continue
  v={};t=None;k=[];c=[];l=True;ag=d.get("markets")or[]
  for aw,m in enumerate(ag):
   if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:l=False;continue
   w=str(m.get("question")or"");V=str(m.get("description")or"");M=str(m.get("groupItemTitle")or"").strip();aq=str(m.get("sportsMarketType")or"").strip().lower()
   if _SOC_ADV_VETO_RE.search(f"{w}\n{V}")or _SOC_SUBPERIOD_OR_PROP_VETO_RE.search(f"{w}\n{M}\n{aq}"):l=False;continue
   f=_parse_clob_tokens(m);H=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
   if not f or H!=["yes","no"]:l=False;continue
   fr,fe=_extract_market_fee_rate(m);an=str(m.get("questionID")or"").strip().lower();ax=int(an[64:],16)if(len(an)==66 and an.startswith("0x"))else aw;G,F=str(m.get("id")or""),str(m.get("conditionId")or"");E="other"in M.lower()or"any other"in w.lower();s,r=-1,-1
   if not E:
    am=_EXACT_SCORE_ITEM_RE.search(M or w)
    if not am:l=False;continue
    s,r=int(am.group(1)),int(am.group(2));p=_norm_team(M or w)
    if y in p and z in p:
     if p.find(y)<p.find(z):s,r=r,s
    elif y in p and z not in p and s<r:s,r=r,s
    elif z in p and y not in p and r>s:s,r=r,s
    if not(0<=s<=5 and 0<=r<=5):l=False;continue
   Q={"market_id":G,"condition_id":F,"question_index":ax,"label":"Any Other"if E else f"{s}-{r}","home_goals":s,"away_goals":r,"yes_token":f[0],"no_token":f[1],"fee_rate":fr,"fee_exponent":fe,"neg_risk":True};k.append(Q)
   if E:t=Q;Y=[1. if max(h,a)>=6 else.0 for(h,a)in SOC2_PLAYED_STATES]+[.0,.0]
   else:v[(s,r)]=Q;ai=1. if(s==0 and r==0)else.0;Y=[1. if(h==s and a==r)else.0 for(h,a)in SOC2_PLAYED_STATES]+[ai,ai]
   aE=[1.-x for x in Y];aj=Q["label"];c.append({"market_id":G,"condition_id":F,"token_id":f[0],"opp_token_id":f[1],"side":"YES","label":f"CS_Y[{aj}]","fee_rate":fr,"fee_exponent":fe,"neg_risk":True,"end_ts":j,"payoff_vec":Y,"strike":float(max(0,s+r))});c.append({"market_id":G,"condition_id":F,"token_id":f[1],"opp_token_id":f[0],"side":"NO","label":f"CS_N[{aj}]","fee_rate":fr,"fee_exponent":fe,"neg_risk":True,"end_ts":j,"payoff_vec":aE,"strike":float(max(0,s+r))})
  if not v:continue
  A=(bool(d.get("negRisk"))and not bool(d.get("negRiskAugmented",False))and l and len(v)==36 and t is not None and len(k)==37);u=str(d.get("negRiskMarketID")or"").strip().lower();J=None
  if A and u.startswith("0x")and len(u)==66:
   k.sort(key=lambda b:int(b["question_index"]))
   if[int(b["question_index"])for b in k]==list(range(37)):J=NegRiskConvertSlateSpec(event_id=str(d.get("id")or""),slug=str(d.get("slug")or""),title=B,neg_risk_market_id=u,neg_risk_augmented=False,total_market_count=37,is_closed_convert_safe=True,end_ts=j,brackets=k)
  if D is not None:
   for m in D.get("markets")or[]:
    if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
    w=str(m.get("question")or"");V=str(m.get("description")or"");M=str(m.get("groupItemTitle")or"").strip();ap=str(m.get("sportsMarketType")or"").strip().lower()
    if _SOC_ADV_VETO_RE.search(f"{w}\n{V}\n{M}")or _SOC_SUBPERIOD_OR_PROP_VETO_RE.search(f"{w}\n{M}\n{ap}"):continue
    f=_parse_clob_tokens(m);H=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
    if not f or H!=["yes","no"]:continue
    fr,fe=_extract_market_fee_rate(m);G,F=str(m.get("id")or""),str(m.get("conditionId")or"")
    if"draw"in M.lower()or"end in a draw"in w.lower():aA=[1. if h==a else.0 for(h,a)in SOC2_PLAYED_STATES]+[1.,.0];az=[1. if h!=a else.0 for(h,a)in SOC2_PLAYED_STATES]+[.0,.5];at="Draw"
    else:
     ab=_teams_match_fuzzy(M,n);aa=_teams_match_fuzzy(M,q)
     if ab and not aa:aA=[1. if h>a else.0 for(h,a)in SOC2_PLAYED_STATES]+[.0,.0];az=[1. if h<=a else.0 for(h,a)in SOC2_PLAYED_STATES]+[1.,.5];at=n[:14]
     elif aa and not ab:aA=[1. if a>h else.0 for(h,a)in SOC2_PLAYED_STATES]+[.0,.0];az=[1. if a<=h else.0 for(h,a)in SOC2_PLAYED_STATES]+[1.,.5];at=q[:14]
     else:continue
    c.append({"market_id":G,"condition_id":F,"token_id":f[0],"opp_token_id":f[1],"side":"YES","label":f"ML_Y[{at}]","fee_rate":fr,"fee_exponent":fe,"neg_risk":True,"end_ts":j,"payoff_vec":aA,"strike":.0});c.append({"market_id":G,"condition_id":F,"token_id":f[1],"opp_token_id":f[0],"side":"NO","label":f"ML_N[{at}]","fee_rate":fr,"fee_exponent":fe,"neg_risk":True,"end_ts":j,"payoff_vec":az,"strike":.0})
  if S is not None:
   for m in S.get("markets")or[]:
    if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
    f=_parse_clob_tokens(m);H=[str(o).strip()for o in _parse_json_list(m.get("outcomes"))]
    if not f or len(H)!=2:continue
    ao=str(m.get("sportsMarketType")or"").strip().lower();I=str(m.get("question")or m.get("groupItemTitle")or"");ac=str(m.get("groupItemTitle")or"").strip();V=str(m.get("description")or"")
    if _SOC_ADV_VETO_RE.search(f"{I}\n{V}")or _SOC_SUBPERIOD_OR_PROP_VETO_RE.search(f"{I}\n{ac}\n{ao}"):continue
    fr,fe=_extract_market_fee_rate(m);G,F=str(m.get("id")or""),str(m.get("conditionId")or"");nr=bool(m.get("negRisk"))
    if ao=="totals"and m.get("line")is not None:
     W=float(m["line"])
     if _is_half_hook(W)and.5<=W<=7.5 and H[0].lower().startswith("over"):aF=[1. if(h+a)>W else.0 for(h,a)in SOC2_PLAYED_STATES]+[.5,.5];aG=[1. if(h+a)<W else.0 for(h,a)in SOC2_PLAYED_STATES]+[.5,.5];c.append({"market_id":G,"condition_id":F,"token_id":f[0],"opp_token_id":f[1],"side":"OVER","label":f"O[{W:g} Goals]","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":j,"payoff_vec":aF,"strike":W});c.append({"market_id":G,"condition_id":F,"token_id":f[1],"opp_token_id":f[0],"side":"UNDER","label":f"U[{W:g} Goals]","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":j,"payoff_vec":aG,"strike":W})
    elif ao in("","both_teams_to_score")and(ao=="both_teams_to_score"or"both teams to score"in I.lower()):
     if[o.lower()for o in H]==["yes","no"]:aD=[1. if(h>=1 and a>=1)else.0 for(h,a)in SOC2_PLAYED_STATES]+[.5,.5];aC=[1. if(h==0 or a==0)else.0 for(h,a)in SOC2_PLAYED_STATES]+[.5,.5];c.append({"market_id":G,"condition_id":F,"token_id":f[0],"opp_token_id":f[1],"side":"YES","label":"BTTS[Yes]","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":j,"payoff_vec":aD,"strike":1.});c.append({"market_id":G,"condition_id":F,"token_id":f[1],"opp_token_id":f[0],"side":"NO","label":"BTTS[No]","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":j,"payoff_vec":aC,"strike":1.})
    elif ao=="spreads"and m.get("line")is not None:
     W=abs(float(m["line"]))
     if _is_half_hook(W)and.5<=W<=5.5:
      X=_SPREAD_FAV_RE.search(I)
      if X:
       T=X.group(1).strip();aI=float(X.group(2));g=_teams_match_fuzzy(T,n);P=_teams_match_fuzzy(T,q)
       if g!=P:
        if aI>0:g=not g
        ah=_teams_match_fuzzy(H[0],n);U,R=(f[0],f[1])if(ah==g)else(f[1],f[0]);ak=[1. if((h-a)>W if g else(a-h)>W)else.0 for(h,a)in SOC2_PLAYED_STATES]+[.5,.5];ay=[1.-x if i<len(SOC2_PLAYED_STATES)else.5 for i,x in enumerate(ak)];av=n[:10]if g else q[:10];au=q[:10]if g else n[:10];c.append({"market_id":G,"condition_id":F,"token_id":U,"opp_token_id":R,"side":"SPREAD","label":f"{av}(-{W:g})","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":j,"payoff_vec":ak,"strike":-W});c.append({"market_id":G,"condition_id":F,"token_id":R,"opp_token_id":U,"side":"SPREAD","label":f"{au}(+{W:g})","fee_rate":fr,"fee_exponent":fe,"neg_risk":nr,"end_ts":j,"payoff_vec":ay,"strike":W})
  N[al]=SoccerExactScoreLattice(game_key=al,game_id=str(d.get("gameId")or(D or{}).get("gameId")or al),title=B,end_ts=j,home_team=n,away_team=q,exact_event_id=str(d.get("id")or""),exact_slug=str(d.get("slug")or""),exact_neg_risk_market_id=u,is_closed_37_slate=A,score_brackets=v,any_other_bracket=t,convert_spec=J,matrix_legs=c)
 return N
def detect_soc2_lattice_boxes_and_converts(lattice,books_by_token,best_asks,max_2leg_cost_net=.99,max_3leg_cost_net=.988,target_budget_usd=120.):
 c=find_state_matrix_dominance_boxes(lattice.matrix_legs,best_asks,max_2leg_cost_net=max_2leg_cost_net,max_3leg_cost_net=max_3leg_cost_net)
 for b in c:b["mode"]=f"SOC2_{b['n_legs']}LEG_LATTICE_BOX";b["title"]=lattice.title;b["game_key"]=lattice.game_key
 a=[]
 if lattice.convert_spec is not None and books_by_token:a=detect_nr2_convert_no_subset_arbs(lattice.convert_spec,books_by_token,target_budget_usd=target_budget_usd)
 return{"matrix_boxes":c,"convert_arbs":a}
def evaluate_soc2_dead_score_no_locks(lattice,live_soccer_board,tracker,now_ts,var_confirm_sec=210.):
 a=None;c=False
 for g in live_soccer_board:
  if g.start_ts>0 and lattice.end_ts>0 and abs(g.start_ts-lattice.end_ts)>10.*3600.:continue
  h=_teams_match_fuzzy(lattice.home_team,g.home_name)and _teams_match_fuzzy(lattice.away_team,g.away_name);i=_teams_match_fuzzy(lattice.home_team,g.away_name)and _teams_match_fuzzy(lattice.away_team,g.home_name)
  if h and i:continue
  if h:a,c=g,False;break
  if i:a,c=g,True;break
 if a is None:return[]
 if a.period>2:
  if(1 in a.linescores_home and 2 in a.linescores_home and 1 in a.linescores_away and 2 in a.linescores_away):e=int(a.linescores_home[1])+int(a.linescores_home[2]);d=int(a.linescores_away[1])+int(a.linescores_away[2]);n=d if c else e;m=e if c else d;b=True
  else:return[]
 else:b=bool(a.completed and a.state=="post");n=a.away_score if c else a.home_score;m=a.home_score if c else a.away_score
 k=tracker.observe_and_confirmed_floor("SOCCER",a.game_id,"HOME_G",n,now_ts,var_confirm_sec,is_final=b);j=tracker.observe_and_confirmed_floor("SOCCER",a.game_id,"AWAY_G",m,now_ts,var_confirm_sec,is_final=b)
 if k==0 and j==0 and not b:return[]
 f=[]
 for(r,q),p in lattice.score_brackets.items():
  l=(r!=k or q!=j)if b else(r<k or q<j)
  if not l:continue
  if(r==0 and q==0)and not b:continue
  f.append({"mode":"SOC2_FINAL_EXACT_SCORE_NO_LOCK"if b else"SOC2_LIVE_DEAD_SCORE_NO_LOCK","game_key":lattice.game_key,"market_id":p["market_id"],"condition_id":p["condition_id"],"token_id":p["no_token"],"opp_token_id":p["yes_token"],"side_label":f"NO[{r}-{q}]","display_label":f"{lattice.title} NO[{r}-{q}] [Confirmed {k}-{j}{' FT'if b else' post-VAR'}]","fee_rate":p["fee_rate"],"fee_exponent":p["fee_exponent"],"neg_risk":True,"p_lock":.999,"close_ts":lattice.end_ts+7200.})
 if(k>=6 or j>=6)and lattice.any_other_bracket is not None and b:o=lattice.any_other_bracket;f.append({"mode":"SOC2_ANY_OTHER_SCORE_YES_LOCK","game_key":lattice.game_key,"market_id":o["market_id"],"condition_id":o["condition_id"],"token_id":o["yes_token"],"opp_token_id":o["no_token"],"side_label":"YES[Any Other]","display_label":f"{lattice.title} YES[Any Other Score] [FT {k}-{j}]","fee_rate":o["fee_rate"],"fee_exponent":o["fee_exponent"],"neg_risk":True,"p_lock":.999,"close_ts":lattice.end_ts+7200.})
 return f
@dataclass
class NflPlayerPropRung:event_id:str;event_slug:str;game_title:str;market_id:str;condition_id:str;player_name:str;player_key:str;stat_type:str;line:float;yes_over_token:str;no_under_token:str;fee_rate:float;fee_exponent:float;kickoff_ts:float;settle_est_ts:float;home_team:str;away_team:str;dnp_resolves_no:bool=False
@dataclass
class NflPlayerPropSlate:event_id:str;slug:str;title:str;kickoff_ts:float;settle_est_ts:float;home_team:str;away_team:str;anytime_td_by_player:Dict[str,NflPlayerPropRung]=field(default_factory=dict);two_plus_td_by_player:Dict[str,NflPlayerPropRung]=field(default_factory=dict);ladders_by_player_stat:Dict[Tuple[str,str],List[NflPlayerPropRung]]=field(default_factory=dict)
_NFL_ALLOWED_OU_SMTS=frozenset({"receptions","receiving_yards","rushing_yards","passing_yards","passing_completions","passing_attempts","passing_touchdowns","longest_reception","longest_rush"});_NFL_TD_PLAYER_RE=re.compile(r"^(.+?)\s*:\s*(?:anytime\s+touchdown|2\+\s*touchdowns|to\s+score\s+(?:a|2\+))\b",re.IGNORECASE);_NFL_WILL_TD_RE=re.compile(r"^will\s+(.+?)\s+score\s+(?:a\s+touchdown|2\+\s*touchdowns|at\s+least\s+2\s+touchdowns)",re.IGNORECASE);_NFL_COLON_PROP_RE=re.compile(r"^([^:]+?)\s*:\s*(.+?)(?:\s+O/U|\s+Over/Under|\s+\d)",re.IGNORECASE)
def _extract_nfl_prop_player(m):
 for d in("groupItemTitle","question"):
  c=str(m.get(d)or"").strip()
  if not c:continue
  for e in(_NFL_TD_PLAYER_RE,_NFL_WILL_TD_RE,_NFL_COLON_PROP_RE):
   f=e.search(c)
   if f:
    b=f.group(1).strip()
    if len(b)>=3 and" vs"not in b.lower():return b
  if":"in c:
   a=c.split(":",1)[0].strip()
   if 3<=len(a)<=40 and" vs"not in a.lower()and"spread"not in a.lower():return a
 return""
def parse_nfl_player_props_event(ev,now_ts=None):
 if ev.get("closed")or ev.get("archived"):return None
 x=str(ev.get("slug")or"").lower()
 if not x.startswith("nfl-"):return None
 d=re.sub(r"\s*-\s*(?:Player Props|More Markets)\s*$","",str(ev.get("title")or""),flags=re.I).strip();u=re.split(r"\s+(?:vs\.?|@)\s+",d,maxsplit=1,flags=re.IGNORECASE)
 if len(u)!=2:return None
 i,j=_norm_team(u[0]),_norm_team(u[1]);b=_parse_iso_ts(ev.get("startTime")or ev.get("gameStartTime")or ev.get("endDate"))or.0
 if b<=.0 or(now_ts is not None and b<now_ts-8.*3600.):return None
 g=b+3.75*3600.;s=str(ev.get("id")or"");c={};a={};e={}
 for m in ev.get("markets")or[]:
  if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
  y=str(m.get("sportsMarketType")or"").strip().lower();n=_parse_clob_tokens(m);w=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
  if not n or len(w)!=2:continue
  B,A=_extract_market_fee_rate(m);t=_extract_nfl_prop_player(m);h=canon_player_name(t)
  if not h:continue
  if y in("anytime_touchdowns","two_plus_touchdowns")and w==["yes","no"]:
   q=f"{m.get('question')or''} {m.get('groupItemTitle')or''}"
   if re.search(r"\b(?:first|last|1st\s+td|1st\s+touchdown|1h|2h|first\s+half|second\s+half|1q|2q|3q|4q|quarter)\b",q,re.IGNORECASE):continue
   f=str(m.get("description")or"").lower();p=bool("50-50"not in f and"void"not in f and re.search(r'not\s+play[^.]*resolve[s]?\s+to\s+"?no"?',f));l=y=="anytime_touchdowns";C=NflPlayerPropRung(event_id=s,event_slug=x,game_title=d,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),player_name=t,player_key=h,stat_type="anytime_td"if l else"two_plus_td",line=.5 if l else 1.5,yes_over_token=n[0],no_under_token=n[1],fee_rate=B,fee_exponent=A,kickoff_ts=b,settle_est_ts=g,home_team=j,away_team=i,dnp_resolves_no=p)
   if l:c[h]=C
   else:a[h]=C
   continue
  if y in _NFL_ALLOWED_OU_SMTS and(w==["over","under"]or w==["yes","no"]):
   v=m.get("line")
   if v is None:continue
   try:z=float(v)
   except(TypeError,Z6):continue
   if z<.5 or not _is_half_hook(z):continue
   e.setdefault((h,y),[]).append(NflPlayerPropRung(event_id=s,event_slug=x,game_title=d,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),player_name=t,player_key=h,stat_type=y,line=z,yes_over_token=n[0],no_under_token=n[1],fee_rate=B,fee_exponent=A,kickoff_ts=b,settle_est_ts=g,home_team=j,away_team=i))
 for k in e:e[k].sort(key=lambda r:r.line)
 if not c and not a and not e:return None
 return NflPlayerPropSlate(event_id=s,slug=x,title=d,kickoff_ts=b,settle_est_ts=g,home_team=j,away_team=i,anytime_td_by_player=c,two_plus_td_by_player=a,ladders_by_player_stat=e)
def detect_nfl_prp1_boxes(slate,best_asks,max_box_cost_net=.992):
 h=[]
 for m,a in slate.anytime_td_by_player.items():
  b=slate.two_plus_td_by_player.get(m)
  if b is None or a.market_id==b.market_id or a.dnp_resolves_no!=b.dnp_resolves_no:continue
  k=best_asks.get(a.yes_over_token);l=best_asks.get(b.no_under_token)
  if k is None or l is None or not(.01<=k<=.99 and.01<=l<=.99):continue
  f=round(_net_unit_ask(float(k),a.fee_rate,a.fee_exponent)+_net_unit_ask(float(l),b.fee_rate,b.fee_exponent),4)
  if f<=max_box_cost_net:h.append({"mode":"NFL_PRP1_TD_POLISH_MIDDLE","event_id":slate.event_id,"slug":slate.slug,"title":slate.title,"player_name":a.player_name,"box_cost_gross":round(float(k)+float(l),4),"box_cost_net":f,"close_ts":slate.settle_est_ts,"leg_a":{"token_id":a.yes_over_token,"opp_token_id":a.no_under_token,"condition_id":a.condition_id,"market_id":a.market_id,"side":"YES","label":f"{a.player_name} Anytime TD","fee_rate":a.fee_rate,"fee_exponent":a.fee_exponent,"neg_risk":False,"strike":.5,"end_ts":slate.settle_est_ts},"leg_b":{"token_id":b.no_under_token,"opp_token_id":b.yes_over_token,"condition_id":b.condition_id,"market_id":b.market_id,"side":"NO","label":f"{b.player_name} NO 2+ TDs","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"strike":1.5,"end_ts":slate.settle_est_ts},"label":f"{a.player_name}: YES(Anytime TD) + NO(2+ TDs)"})
 for(_,e),g in slate.ladders_by_player_stat.items():
  for i in range(len(g)):
   c=g[i];k=best_asks.get(c.yes_over_token)
   if k is None or not(.02<=k<=.98):continue
   for j in range(i+1,len(g)):
    d=g[j]
    if d.line<=c.line+.1 or c.market_id==d.market_id:continue
    l=best_asks.get(d.no_under_token)
    if l is None or not(.02<=l<=.98):continue
    f=round(_net_unit_ask(float(k),c.fee_rate,c.fee_exponent)+_net_unit_ask(float(l),d.fee_rate,d.fee_exponent),4)
    if f<=max_box_cost_net:h.append({"mode":"NFL_PRP1_STAT_CORRIDOR","event_id":slate.event_id,"slug":slate.slug,"title":slate.title,"player_name":c.player_name,"stat_type":e,"box_cost_gross":round(float(k)+float(l),4),"box_cost_net":f,"close_ts":slate.settle_est_ts,"leg_a":{"token_id":c.yes_over_token,"opp_token_id":c.no_under_token,"condition_id":c.condition_id,"market_id":c.market_id,"side":"OVER","label":f"{c.player_name} {e} O{c.line:g}","fee_rate":c.fee_rate,"fee_exponent":c.fee_exponent,"neg_risk":False,"strike":c.line,"end_ts":slate.settle_est_ts},"leg_b":{"token_id":d.no_under_token,"opp_token_id":d.yes_over_token,"condition_id":d.condition_id,"market_id":d.market_id,"side":"UNDER","label":f"{d.player_name} {e} U{d.line:g}","fee_rate":d.fee_rate,"fee_exponent":d.fee_exponent,"neg_risk":False,"strike":d.line,"end_ts":slate.settle_est_ts},"label":f"{c.player_name} {e} O{c.line:g} + U{d.line:g}"})
 h.sort(key=lambda x:float(x["box_cost_net"]));return h
def parse_espn_nfl_summary(summary_json):
 g={};d=[];b=set()
 for l in((summary_json or{}).get("boxscore")or{}).get("players")or[]:
  s=str((l.get("team")or{}).get("id")or"")
  for f in l.get("statistics")or[]:
   u=str(f.get("name")or"").lower();v=[str(k)for k in(f.get("keys")or f.get("labels")or[])]
   for A in f.get("athletes")or[]:
    t=canon_player_name(str((A.get("athlete")or{}).get("displayName")or""))
    if not t:continue
    if A.get("didNotPlay"):d.append((s,t));continue
    p=[str(x)for x in(A.get("stats")or[])]
    if not p:continue
    b.add(s);c=g.setdefault(t,{"rush_rec_tds":0})
    def a(key_aliases):
     for k,x in enumerate(v):
      if x in key_aliases and k<len(p):
       try:return int(float(p[k].strip()))
       except Z6:return None
     return None
    if u=="passing":
     for idx_k,kk in enumerate(v):
      if("completions"in kk or kk.upper()=="C/ATT")and idx_k<len(p)and"/"in p[idx_k]:
       H,G=p[idx_k].split("/",1)
       try:c["passing_completions"]=int(H);c["passing_attempts"]=int(G)
       except Z6:pass
     K=a(("passingYards","YDS"));D=a(("passingTouchdowns","TD"))
     if K is not None:c["passing_yards"]=K
     if D is not None:c["passing_touchdowns"]=D
    elif u=="rushing":
     M=a(("rushingYards","YDS"));F=a(("rushingTouchdowns","TD"));J=a(("longRushing","LONG"))
     if M is not None:c["rushing_yards"]=M
     if J is not None:c["longest_rush"]=J
     if F is not None:c["rushing_tds"]=F
    elif u=="receiving":
     L=a(("receptions","REC"));E=a(("receivingYards","YDS"));y=a(("receivingTouchdowns","TD"));w=a(("longReception","LONG"))
     if L is not None:c["receptions"]=L
     if E is not None:c["receiving_yards"]=E
     if w is not None:c["longest_reception"]=w
     if y is not None:c["receiving_tds"]=y
    elif u in("defensive","kickreturns","puntreturns","fumbles","interceptions"):
     B=a(("defensiveTouchdowns","kickReturnTouchdowns","puntReturnTouchdowns","fumbleRecoveryTouchdowns","interceptionTouchdowns","touchdowns","TD"))
     if B is not None and B>0:c["non_off_tds"]=int(c.get("non_off_tds",0))+B
 for c in g.values():c["rush_rec_tds"]=int(c.get("rushing_tds",0))+int(c.get("receiving_tds",0));c["all_tds"]=int(c["rush_rec_tds"])+int(c.get("non_off_tds",0))
 e=[]
 for h in(summary_json or{}).get("scoringPlays")or[]:
  if not Z0(h,dict):continue
  m=str(((h.get("scoringType")or{}).get("abbreviation")or(h.get("type")or{}).get("text")or"")).upper();o=str(h.get("text")or"")
  if"TD"in m or"TOUCHDOWN"in m or"touchdown"in o.lower():e.append(canon_player_name(o))
 j={O for(P,O)in d if P in b and O not in g};r,i,n,C="pre",False,0,"";q=((summary_json or{}).get("header")or{}).get("competitions")or[]
 if q:I=q[0];C=str(I.get("id")or"");N=I.get("status")or{};z=N.get("type")or{};r=str(z.get("state")or"pre").lower();i=bool(z.get("completed"));n=int(N.get("period")or 0)
 return{"game_id":C,"state":r,"completed":i,"period":n,"players":g,"inactive_players":j,"td_scoring_texts":e}
def fetch_espn_nfl_summary_sync(espn_game_id,timeout=5.):c=ESPN_NFL_SUMMARY_URL.format(game_id=espn_game_id);b=urllib.request.Request(c,headers={"User-Agent":"DominusSportsOracle/1.0"});a=json.loads(urllib.request.urlopen(b,timeout=timeout).read().decode("utf-8"));return parse_espn_nfl_summary(a)
def evaluate_nfl_prp1_live_locks(slate,nfl_summary,tracker,now_ts,play_confirm_sec=240.,td_confirm_sec=180.):
 r=str(nfl_summary.get("state")or"pre").lower()
 if r not in("in","post"):return[]
 a=bool(nfl_summary.get("completed")and r=="post");v=str(nfl_summary.get("game_id")or slate.event_id);k=nfl_summary.get("players")or{};n=set(nfl_summary.get("inactive_players")or set());p=list(nfl_summary.get("td_scoring_texts")or[]);d=[]
 for s,l,u in((slate.anytime_td_by_player,1,"Anytime TD"),(slate.two_plus_td_by_player,2,"2+ TDs")):
  for i,b in s.items():
   e=k.get(i)
   if e is not None:
    h=int(e.get("all_tds",e.get("rush_rec_tds",0)));j=tracker.observe_and_confirmed_floor("NFL",v,f"TD:{i}",h,now_ts,td_confirm_sec,is_final=a)
    if j>=l:d.append({"mode":"NFL_PRP1_TD_CLINCH_LOCK","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.yes_over_token,"opp_token_id":b.no_under_token,"side_label":"YES","display_label":f"{b.player_name} {u} YES [Confirmed TDs={j}]","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"p_lock":.999 if a else.998,"close_ts":b.settle_est_ts})
    elif a and h<l:
     if any(i in w for w in p):continue
     d.append({"mode":"NFL_PRP1_FINAL_TD_NO_LOCK","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.no_under_token,"opp_token_id":b.yes_over_token,"side_label":"NO","display_label":f"{b.player_name} {u} NO [Final TDs={h}]","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"p_lock":.999,"close_ts":b.settle_est_ts})
   elif i in n and a and b.dnp_resolves_no:d.append({"mode":"NFL_PRP1_INACTIVE_DNP_NO_LOCK","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.no_under_token,"opp_token_id":b.yes_over_token,"side_label":"NO","display_label":f"{b.player_name} {u} NO [Official Final DNP->No]","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"p_lock":.998,"close_ts":b.settle_est_ts})
 for(i,c),q in slate.ladders_by_player_stat.items():
  e=k.get(i)
  if not e or c not in e:continue
  f=int(e[c])
  if c in("longest_reception","longest_rush","receptions","passing_completions","passing_attempts","passing_touchdowns"):
   t=td_confirm_sec if c=="passing_touchdowns"else play_confirm_sec;o=tracker.observe_and_confirmed_floor("NFL",v,f"{c}:{i}",f,now_ts,t,is_final=a);m=1 if(a or c=="passing_touchdowns")else 2
   for b in q:
    if o>=int(math.floor(b.line))+m:d.append({"mode":"NFL_PRP1_MAX_PLAY_LOCK"if c.startswith("longest_")else"NFL_PRP1_COUNTER_LOCK","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.yes_over_token,"opp_token_id":b.no_under_token,"side_label":"OVER","display_label":f"{b.player_name} {c} O{b.line:g} [Confirmed={o}]","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"p_lock":.999 if a else.998,"close_ts":b.settle_est_ts})
    elif a and f<=int(math.floor(b.line))-1:d.append({"mode":"NFL_PRP1_FINAL_UNDER_LOCK","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.no_under_token,"opp_token_id":b.yes_over_token,"side_label":"UNDER","display_label":f"{b.player_name} {c} U{b.line:g} [Final={f}]","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"p_lock":.999,"close_ts":b.settle_est_ts})
  elif a and c in("passing_yards","rushing_yards","receiving_yards"):
   for b in q:
    if abs(float(f)-b.line)>=2.5:g=float(f)>b.line;d.append({"mode":"NFL_PRP1_FINAL_YARDAGE_LOCK","market_id":b.market_id,"condition_id":b.condition_id,"token_id":b.yes_over_token if g else b.no_under_token,"opp_token_id":b.no_under_token if g else b.yes_over_token,"side_label":"OVER"if g else"UNDER","display_label":f"{b.player_name} {c} {'O'if g else'U'}{b.line:g} [Final={f}]","fee_rate":b.fee_rate,"fee_exponent":b.fee_exponent,"neg_risk":False,"p_lock":.998,"close_ts":b.settle_est_ts})
 return d
def detect_sum1_frechet_triangles(bundle,best_asks,max_3leg_cost_net=.99):
 a=[];i=[m for m in bundle.markets if m.period_scope=="FG"and m.kind=="TEAM_TOTAL"and m.team_side==bundle.away_team and m.line is not None];j=[m for m in bundle.markets if m.period_scope=="FG"and m.kind=="TEAM_TOTAL"and m.team_side==bundle.home_team and m.line is not None];y=[m for m in bundle.markets if m.period_scope=="FG"and m.kind=="TOTAL"and m.line is not None]
 if i and j and y:a.append(("SUM1_AWAY_HOME_FG_TOTAL",i,j,y))
 u=[m for m in bundle.markets if m.period_scope=="Q1"and m.kind=="TOTAL"and m.line is not None];v=[m for m in bundle.markets if m.period_scope=="Q2"and m.kind=="TOTAL"and m.line is not None];w=[m for m in bundle.markets if m.period_scope=="1H"and m.kind=="TOTAL"and m.line is not None]
 if u and v and w:a.append(("SUM1_Q1_Q2_1H_TOTAL",u,v,w))
 if bundle.sport=="NBA":
  for C in(bundle.away_team,bundle.home_team):
   l=[m for m in bundle.markets if m.period_scope=="1H"and m.kind=="TEAM_TOTAL"and m.team_side==C and m.line is not None];n=[m for m in bundle.markets if m.period_scope=="2H"and m.kind=="TEAM_TOTAL"and m.team_side==C and m.line is not None];o=[m for m in bundle.markets if m.period_scope=="FG"and m.kind=="TEAM_TOTAL"and m.team_side==C and m.line is not None]
   if l and n and o:a.append((f"SUM1_1H_2H_FG_TEAM_{C.upper()[:8]}",l,n,o))
 k=[]
 for b,J,K,L in a:
  for p in J:
   G=float(p.line);D=int(math.floor(G));c=best_asks.get(p.tok_0);d=best_asks.get(p.tok_1)
   for q in K:
    if p.market_id==q.market_id:continue
    H=float(q.line);E=int(math.floor(H));e=best_asks.get(q.tok_0);f=best_asks.get(q.tok_1)
    for r in L:
     if r.market_id in(p.market_id,q.market_id):continue
     I=float(r.line);F=int(math.floor(I));g=best_asks.get(r.tok_0);h=best_asks.get(r.tok_1)
     if F>=D+E and c is not None and e is not None and h is not None:
      t=round(_net_unit_ask(float(c),p.fee_rate,p.fee_exponent)+_net_unit_ask(float(e),q.fee_rate,q.fee_exponent)+_net_unit_ask(float(h),r.fee_rate,r.fee_exponent),4)
      if t<=max_3leg_cost_net:z=_leg_dict_from_subspec(p,True);A=_leg_dict_from_subspec(q,True);B=_leg_dict_from_subspec(r,False);k.append({"mode":f"{b}_UPPER","sport":bundle.sport,"event_id":bundle.event_id,"slug":bundle.slug,"title":bundle.title,"n_legs":3,"box_cost_gross":round(float(c)+float(e)+float(h),4),"box_cost_net":t,"close_ts":max(z["end_ts"],A["end_ts"],B["end_ts"]),"legs":[z,A,B],"label":f"{bundle.title}: {z['label']} + {A['label']} + {B['label']}"})
     if F<=D+E+1 and d is not None and f is not None and g is not None:
      s=round(_net_unit_ask(float(d),p.fee_rate,p.fee_exponent)+_net_unit_ask(float(f),q.fee_rate,q.fee_exponent)+_net_unit_ask(float(g),r.fee_rate,r.fee_exponent),4)
      if s<=max_3leg_cost_net:z=_leg_dict_from_subspec(p,False);A=_leg_dict_from_subspec(q,False);B=_leg_dict_from_subspec(r,True);k.append({"mode":f"{b}_LOWER","sport":bundle.sport,"event_id":bundle.event_id,"slug":bundle.slug,"title":bundle.title,"n_legs":3,"box_cost_gross":round(float(d)+float(f)+float(g),4),"box_cost_net":s,"close_ts":max(z["end_ts"],A["end_ts"],B["end_ts"]),"legs":[z,A,B],"label":f"{bundle.title}: {z['label']} + {A['label']} + {B['label']}"})
 k.sort(key=lambda x:float(x["box_cost_net"]));return k
@dataclass
class CryptoCloseRungSpec:event_id:str;slug:str;asset:str;market_id:str;condition_id:str;question:str;strike:float;direction:str;close_ts:float;yes_token:str;no_token:str;fee_rate:float;fee_exponent:float
_CRYPTO_SLUG_ASSET_MAP=(("bitcoin-","BTC"),("btc-","BTC"),("ethereum-","ETH"),("eth-","ETH"),("solana-","SOL"),("sol-","SOL"),("xrp-","XRP"),("bnb-","BNB"),("dogecoin-","DOGE"),("doge-","DOGE"))
def parse_binance_terminal_close_event(ev):
 if ev.get("closed")or ev.get("archived"):return[]
 f=str(ev.get("slug")or"").lower()
 if any(w in f for w in("hit-price","up-or-down","updown","5m","15m")):return[]
 d=next((s for r,s in _CRYPTO_SLUG_ASSET_MAP if f.startswith(r)),"")
 if not d:return[]
 c=_parse_iso_ts(ev.get("endDate"))or.0
 if c<=.0:return[]
 j=[]
 for m in ev.get("markets")or[]:
  if m.get("closed")or m.get("archived")or m.get("acceptingOrders")is False:continue
  q=str(m.get("question")or"");l=str(m.get("groupItemTitle")or"");e=str(m.get("description")or ev.get("description")or"").lower()
  if"binance"not in e or"chain.link"in e or"pyth.network"in e:continue
  k=q.lower()
  if any(w in k for w in("reach","hit","touch","dip","between")):continue
  if not any(w in k for w in("above","below","over","under","greater than","less than")):continue
  if re.search(r"\d[\d,]*\s*[-–to]+\s*\$?\d",l):continue
  b="DOWN"if any(w in k for w in("below","under","less than"))else"UP";a=parse_strike_from_text(q,l);g=_parse_clob_tokens(m);i=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
  if not a or a<=.0 or not g or i!=["yes","no"]:continue
  p,n=_extract_market_fee_rate(m);h=_parse_iso_ts(m.get("endDate"))or c;j.append(CryptoCloseRungSpec(event_id=str(ev.get("id")or""),slug=f,asset=d,market_id=str(m.get("id")or""),condition_id=str(m.get("conditionId")or""),question=q,strike=a,direction=b,close_ts=h,yes_token=g[0],no_token=g[1],fee_rate=p,fee_exponent=n))
 return j
def detect_cry_inc1_binance_inclusion_boxes(hit_rungs,close_rungs,best_asks,now_ts,max_box_cost_net=.992):
 b=[h for h in hit_rungs if h.resolved_yes is None and h.end_ts>now_ts+120. and h.asset!="HYPE"];n=[]
 for d in close_rungs:
  if d.close_ts<=now_ts+120. or d.asset=="HYPE":continue
  j=best_asks.get(d.no_token)
  if j is None or not(.01<=j<=.98):continue
  o=_net_unit_ask(float(j),d.fee_rate,d.fee_exponent)
  for l in b:
   if l.asset!=d.asset or l.direction!=d.direction or l.market_id==d.market_id:continue
   if not(l.start_ts<=now_ts and l.start_ts<=d.close_ts-60. and d.close_ts<=l.end_ts):continue
   c=(l.strike<=d.strike+1e-9)if d.direction=="UP"else(l.strike>=d.strike-1e-9)
   if not c:continue
   e=best_asks.get(l.yes_token)
   if e is None or not(.01<=e<=.98):continue
   m=round(o+_net_unit_ask(float(e),l.fee_rate,l.fee_exponent),4)
   if m<=max_box_cost_net:a="↑"if d.direction=="UP"else"↓";n.append({"mode":"CRY_INC1_CLOSE_SUBSET_HIT","asset":d.asset,"direction":d.direction,"box_cost_gross":round(float(j)+float(e),4),"box_cost_net":m,"close_ts":max(d.close_ts,l.end_ts),"leg_a":{"token_id":d.no_token,"opp_token_id":d.yes_token,"condition_id":d.condition_id,"market_id":d.market_id,"side":"NO","label":f"NO[{d.asset} Close {a}{d.strike:g}]","fee_rate":d.fee_rate,"fee_exponent":d.fee_exponent,"neg_risk":False,"strike":d.strike,"end_ts":d.close_ts},"leg_b":{"token_id":l.yes_token,"opp_token_id":l.no_token,"condition_id":l.condition_id,"market_id":l.market_id,"side":"YES","label":f"YES[{d.asset} {l.horizon_group} Hit {a}{l.strike:g}]","fee_rate":l.fee_rate,"fee_exponent":l.fee_exponent,"neg_risk":False,"strike":l.strike,"end_ts":l.end_ts},"label":f"{d.asset} NO(Close {a}{d.strike:g}) + YES({l.horizon_group} Hit {a}{l.strike:g})"})
 for g in b:
  k=best_asks.get(g.no_token)
  if k is None or not(.01<=k<=.98):continue
  p=_net_unit_ask(float(k),g.fee_rate,g.fee_exponent)
  for i in b:
   if(i.asset!=g.asset or i.direction!=g.direction or i.event_id==g.event_id or i.market_id==g.market_id):continue
   if not(i.start_ts<=g.start_ts+1e-6 and i.end_ts>=g.end_ts+1800.):continue
   c=(i.strike<=g.strike+1e-9)if g.direction=="UP"else(i.strike>=g.strike-1e-9)
   if not c:continue
   f=best_asks.get(i.yes_token)
   if f is None or not(.01<=f<=.98):continue
   m=round(p+_net_unit_ask(float(f),i.fee_rate,i.fee_exponent),4)
   if m<=max_box_cost_net:a="↑"if g.direction=="UP"else"↓";n.append({"mode":"CRY_INC1_SUBWINDOW_HIT_INCLUSION","asset":g.asset,"direction":g.direction,"box_cost_gross":round(float(k)+float(f),4),"box_cost_net":m,"close_ts":i.end_ts,"leg_a":{"token_id":g.no_token,"opp_token_id":g.yes_token,"condition_id":g.condition_id,"market_id":g.market_id,"side":"NO","label":f"NO[{g.asset} {g.horizon_group} {a}{g.strike:g}]","fee_rate":g.fee_rate,"fee_exponent":g.fee_exponent,"neg_risk":False,"strike":g.strike,"end_ts":g.end_ts},"leg_b":{"token_id":i.yes_token,"opp_token_id":i.no_token,"condition_id":i.condition_id,"market_id":i.market_id,"side":"YES","label":f"YES[{i.asset} {i.horizon_group} {a}{i.strike:g}]","fee_rate":i.fee_rate,"fee_exponent":i.fee_exponent,"neg_risk":False,"strike":i.strike,"end_ts":i.end_ts},"label":f"{g.asset} NO({g.horizon_group} {a}{g.strike:g}) + YES({i.horizon_group} {a}{i.strike:g})"})
 n.sort(key=lambda x:float(x["box_cost_net"]));return n
def evaluate_mkr_lock1_post_clinch_rebate_bid(*,token_id,opp_token_id,market_id,condition_id,display_label,source_sleeve,p_lock,close_ts,now_ts,best_bid,best_ask,opp_best_bid,fee_rate=.05,fee_exponent=1.,maker_rebate_share=.2,neg_risk=False,tick_size=.001,min_maker_bid=.96,max_maker_bid=.991,min_net_edge_ps=.006,max_tte_sec=14400.):
 if p_lock<.997:return None
 k=float(close_ts)-float(now_ts)
 if not(60.<=k<=max_tte_sec):return None
 if opp_best_bid is not None and float(opp_best_bid)>.03:return None
 if best_ask is not None and float(best_ask)>.0:
  h=_net_unit_ask(float(best_ask),fee_rate,fee_exponent)
  if h<=.988:return None
 i=max(.001,float(tick_size));e=(float(best_ask)-i)if(best_ask is not None and float(best_ask)>.0)else max_maker_bid;a=min(float(max_maker_bid),e,float(p_lock)-min_net_edge_ps+.002)
 if a<min_maker_bid-1e-9:return None
 if best_bid is not None and float(best_bid)>=min_maker_bid:g=min(a,float(best_bid)+i)
 else:g=min(a,.986)
 j=math.floor((g+1e-9)/i);b=round(j*i,4)
 if not(min_maker_bid<=b<=max_maker_bid):return None
 if best_ask is not None and float(best_ask)>.0 and b>=float(best_ask)-1e-9:return None
 f=(float(maker_rebate_share)*float(fee_rate)*((b*(1.-b))**float(fee_exponent))if fee_rate>.0 else.0);c=round(b-f,6);d=round(float(p_lock)-c,6)
 if d<min_net_edge_ps:return None
 return{"mode":"MKR_LOCK1_POST_CLINCH_REBATE_BID","source_sleeve":source_sleeve,"token_id":token_id,"opp_token_id":opp_token_id,"market_id":market_id,"condition_id":condition_id,"display_label":f"MKR_LOCK[{display_label}] @{b:.3f}","post_only_bid":b,"maker_rebate_per_share":round(f,6),"effective_net_cost_per_share":c,"expected_net_edge_per_share":d,"p_lock":round(float(p_lock),5),"fee_rate":float(fee_rate),"fee_exponent":float(fee_exponent),"neg_risk":bool(neg_risk),"close_ts":float(close_ts),"tte_sec":round(k,1)}
def evaluate_mkr_lock1_queue_optimal_bid(*,token_id,opp_token_id,market_id,condition_id,display_label,source_sleeve,p_lock,close_ts,now_ts,bids_ladder,asks_ladder,opp_best_bid,order_shares=20.,fee_rate=.05,fee_exponent=1.,maker_rebate_share=.2,neg_risk=False,tick_size=.001,book_imbalance=.0):
 from src.polymarket_research.universal_arb_verifier import InstrumentOrderBook as c;from src.polymarket_research.v7_models_zero_loss_maker import optimize_post_clinch_rebate_maker_bid as a;d=float(close_ts)-float(now_ts)
 if p_lock<.997 or not(60.<=d<=14400.):return None
 if opp_best_bid is not None and float(opp_best_bid)>.03:return None
 e=c.from_raw(token_id,{"bids":[[float(p),float(s)]for p,s in bids_ladder],"asks":[[float(p),float(s)]for p,s in asks_ladder]},market_id=market_id,condition_id=condition_id,fee_rate=fee_rate,fee_exponent=fee_exponent,tick_size=tick_size);b=a(book=e,opp_token_id=opp_token_id,p_lock=p_lock,tte_hours=d/3600.,order_shares=order_shares,fee_rate=fee_rate,fee_exponent=fee_exponent,maker_rebate_share=maker_rebate_share,book_imbalance=book_imbalance)
 if b is None:return None
 return{"mode":"V7_MKR_LOCK1_QUEUE_OPTIMAL_BID","source_sleeve":source_sleeve,"token_id":token_id,"opp_token_id":opp_token_id,"market_id":market_id,"condition_id":condition_id,"display_label":f"V7_MKR_LOCK[{display_label}] @{b.optimal_tick_price:.3f}","post_only_bid":b.optimal_tick_price,"maker_rebate_per_share":b.maker_rebate_per_share,"effective_net_cost_per_share":round(b.optimal_tick_price-b.maker_rebate_per_share,6),"expected_net_edge_per_share":b.worst_case_edge_per_share,"estimated_fill_prob":b.estimated_fill_prob,"expected_captured_bps_per_hr":b.expected_captured_bps_per_hr,"p_lock":round(float(p_lock),5),"neg_risk":bool(neg_risk),"close_ts":float(close_ts),"tte_sec":round(d,1)}
def scan_soc_corner_dominance_pairs(events,asks_by_token,*,max_box_cost_net=.985):
 M=[]
 for N in events or():
  if not Z0(N,Mapping)or N.get("closed")or N.get("archived"):continue
  F=str(N.get("title")or"");A=[];K=[]
  for m in N.get("markets")or():
   if not Z0(m,Mapping)or m.get("closed")or m.get("archived")or m.get("negRisk"):continue
   q=str(m.get("question")or m.get("groupItemTitle")or"");u=str(m.get("description")or"");P=str(m.get("sportsMarketType")or"").lower();O=f"{q} {P}".lower()
   if"corner"not in O or _SOC_ADV_VETO_RE.search(f"{q}\n{u}"):continue
   d=_parse_clob_tokens(m);t=[str(o).strip().lower()for o in _parse_json_list(m.get("outcomes"))]
   if len(d)!=2 or len(t)!=2 or m.get("line")is None:continue
   S=float(m["line"]);H,I=(d[1],d[0])if("under"in t[0]and"over"in t[1])else(d[0],d[1]);R,Q=_extract_market_fee_rate(m);L,J=str(m.get("id")or""),str(m.get("conditionId")or"");i=str(m.get("fallbackResolutionType")or"").strip().lower();j=bool(_SOC_CORNER_INCOMP_1H_RE.search(u));l=bool(re.search(r"\b(?:1h|h1|first\s+half|1st\s+half)\b",O));n=bool(re.search(r"\b(?:2h|h2|second\s+half|2nd\s+half)\b",O))
   if l or n or"team"in O:G="1H"if l else("2H"if n else"TEAM");A.append((G,S,I,R,Q,L,J,j,i))
   else:K.append((S,H,R,Q,L,J,j,i))
  for G,p,c,y,w,s,C,E,h in A:
   f=asks_by_token.get(c)
   if f is None or f<=.0:continue
   for z,k,x,v,r,B,D,g in K:
    b=((h!=g)and((h and g)or(h in("none","equal_split"))or(g in("none","equal_split"))))
    if s==r or p<z-1e-9 or E!=D or b:continue
    e=asks_by_token.get(k)
    if e is None or e<=.0:continue
    a=round(_net_unit_ask(f,y,w)+_net_unit_ask(e,x,v),6)
    if a<=max_box_cost_net:M.append({"sleeve":"SOC_CORNERS","title":F,"label":f"{G} Corners Under {p:g} + FG Over {z:g}","leg_a":{"token_id":c,"market_id":s,"condition_id":C,"fee_rate":y,"fee_exponent":w},"leg_b":{"token_id":k,"market_id":r,"condition_id":B,"fee_rate":x,"fee_exponent":v},"box_cost_net":a,"edge_ps":round(1.-a,6)})
 return M
# ======================================================================================
# [16/16] MODULE: src/polymarket_research/alpha_124_shadow_daemon.py
# PURPOSE: Unified Multi-Vertical Shadow Daemon (Crypto, Weather METAR/HKO, Pyth Commodities/Metals/Equities, Sports, UMA Bonds, Frontier v2/v3/v4)
# ======================================================================================

Z0=isinstance;Z1=getattr;Z2=hasattr;Z5=Exception;Z6=ValueError;Z7=TypeError
import argparse;import asyncio;import collections;import json;import logging;import math;import os;import re;import sqlite3;import sys;import time;from datetime import datetime,timezone;from pathlib import Path;from typing import Any,Deque,Dict,List,Mapping,Optional,Set,Tuple;from zoneinfo import ZoneInfo
try:import aiohttp
except ImportError:aiohttp=None
PROJECT_ROOT=Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT)not in sys.path:sys.path.insert(0,str(PROJECT_ROOT))
from src.polymarket_research.barrier_onetouch_svi_engine import(ASSET_BINANCE_SYMBOL,BINANCE_FAPI_URL,HIT_SERIES,BarrierRungSpec,detect_barrier_monotonicity_boxes,evaluate_barrier_no_net_ev,fetch_binance_window_extremes_sync,first_passage_touch_prob,get_wing_implied_vol,parse_hit_event);from src.polymarket_research.multistrike_svi_scalper import(DAILY_UPDOWN_SERIES,NEGRISK_SERIES,STRIKE_SERIES,ZERO_FEE_PYTH_DAILY_SERIES,DailyUpDownSpec,NegRiskBracketSpec,StrikeRungSpec,_fast_norm_cdf,build_negrisk_cross_box_bundles,detect_ladder_monotonicity_boxes,evaluate_coherent_strike_ladder,evaluate_svi_digital_fair_value,parse_daily_updown_event,parse_multistrike_event,parse_negrisk_bracket_event);from src.polymarket_research.net_alpha_opportunity_engine import(publish_global_positions_shm,rank_opportunities_capital_auction,read_global_positions_shm,scan_binary_complete_set_arb);from src.polymarket_research.orderflow_wfo_simulators import(compute_d1_legging_drag_haircut,compute_d1_maker_anchor_drag_haircut);from src.polymarket_research.riskless_machine_gun_engine import is_reward_locked_carry_live_ready;from src.polymarket_research.same_oracle_dominance_box import(DOMINANCE_ASSETS,DOMINANCE_SERIES_SLUGS,EMPIRICAL_BOX_ASSET_CAPS_USD,MIN_CORRIDOR_BPS_BY_ASSET,METAL_DOMINANCE_ASSETS,METAL_DOMINANCE_SERIES_SLUGS,TwapCandleMarketSpec,build_crypto_price_query_url,build_deterministic_updown_event_slug,build_own_gamma_event_url,build_prev_15m_gamma_event_url,build_prev_5m_gamma_event_url,determine_dominance_legs,parse_authoritative_close_price,parse_authoritative_open_price,parse_closed_gamma_event_settlement,parse_metal_forex_candle_event,parse_twap_candle_event,verify_same_oracle_pair,walk_equal_shares_dominance_box,walk_equal_shares_multi_leg_box);from src.polymarket_research.exact_twap_lock_engine import(compute_exact_twap_lock_probability,read_shm_usd_anchor)
try:from src.polymarket_research.polymarket_ws_streams import PolymarketChainlinkLiveStream
except ImportError:
 try:from polymarket_ws_streams import PolymarketChainlinkLiveStream
 except ImportError:PolymarketChainlinkLiveStream=None
try:from src.polymarket_research.riskless_fast_feeds import PolygonScopedLogsWs,PythHermesStream
except Z5:PolygonScopedLogsWs=None;PythHermesStream=None
try:from src.polymarket_research.economic_attribution_ledger import(GLOBAL_DECAY_TRACKER as _STAGE_B_DECAY_TRACKER,emit_funnel_event as _stage_b_emit_funnel)
except Z5:_STAGE_B_DECAY_TRACKER=None;_stage_b_emit_funnel=None
from src.polymarket_research.weather_metar_engine import(HIGH_VOLUME_WEATHER_SERIES,MetarObservation,WeatherEventSpec,celsius_to_market_int,compute_adaptive_metar_poll_ttl,compute_weather_probabilities,evaluate_weather_event_slate,fetch_live_ensemble_hourly_sync,fetch_metar_observations_sync,fetch_taf_extremes_sync,parse_weather_event);from src.polymarket_research.tradfi_sports_zero_fee_engine import(MULTI_SPORT_CORRIDOR_SERIES,NBA_SERIES_SLUGS,PYTH_ASSET_CONFIG,PYTH_CLOSE_SERIES,PYTH_HIT_SERIES,ZERO_FEE_NEGRISK_SERIES,MultiSportCorridorSpec,NbaGameSpec,NegRiskConvertSlateSpec,PythBarrierRungSpec,PythCloseRungSpec,ZeroFeeNegRiskSlateSpec,compute_effective_trading_hours,detect_multi_sport_corridor_boxes,detect_nba_dominance_boxes,detect_negrisk_convert_positions_arbs,detect_negrisk_no_pair_boxes,detect_pyth_calendar_inclusion_boxes,detect_pyth_close_vs_hit_boxes,evaluate_pyth_session_barrier_no_lock,evaluate_pyth_session_close_lock,fetch_pyth_intraday_or_spot_sync,fetch_yahoo_1m_intraday_sync,is_same_continuous_session,parse_multi_sport_corridor_event,parse_nba_zero_fee_event,parse_negrisk_convert_event,parse_pyth_close_event,parse_pyth_hit_event,parse_zero_fee_negrisk_slate,window_extremes_from_bars,_extract_market_fee_rate,_parse_clob_tokens,_parse_iso_ts);from src.polymarket_research.macro_counting_ctf_engine import(ALL_FOMC_MASK,ALL_OIL_SENATE_MASK,COUNTING_SERIES_HANDLES,FOMC_PARLAY_SERIES,GAS_SERIES_SLUGS,HOURLY_BINANCE_SERIES,NY_TZ,OIL_SENATE_SLUGS,XTRACKER_ALL_HANDLES,CountingSlateSpec,build_fomc_truth_table_legs,build_oil_senate_truth_table_legs,detect_counting_pruned_exhaustive_yes_slate,detect_counting_subwindow_boxes,detect_d2_12pm_binance_boxes,evaluate_counting_dead_no_locks,evaluate_locked_market_reward_carry,evaluate_pyth_catalyst_shock,extract_xtracker_active_event_slugs,fetch_aaa_national_gas_sync,fetch_xtracker_user_stats_sync,find_cross_event_bitmask_boxes,is_in_scheduled_macro_catalyst_window,parse_counting_slate_event,parse_gas_daily_bracket,poll_macro_catalyst_feeds_sync,scan_gas_r0_from_gamma_events,walk_equal_shares_overround_bids,walk_position_overround_bid_unwind);from src.polymarket_research.uma_nba_endgame_engine import(LiveNbaGameState,evaluate_nba_endgame_locks,fetch_espn_nba_scoreboard_sync,is_objective_uma_market,match_nba_live_game,verify_uma_against_nba_live,verify_uma_onchain_proposal_sync);from src.polymarket_research.riskless_frontier_v2_engine import(BOP_2026_SLUGS,EsportsBo3Spec,NbaPlayerPropSlate,SoccerRegulationTree,build_lp1_bop_2026_truth_legs,build_lp1_nba_exact_margin_bundle,detect_nr2_convert_no_subset_arbs,detect_soc1_regulation_boxes,detect_sp4_milestone_ladder_boxes,evaluate_api1_esports_bo3_opportunities,evaluate_sp4_ingame_clinch_locks,fetch_espn_nba_boxscore_players_sync,find_state_matrix_dominance_boxes,link_and_parse_soccer_regulation_trees,parse_esports_bo3_event,parse_nba_player_props_from_event,verify_bond2_moov2_final_hour_sync,verify_negrisk_adapter_slate_sync);from src.polymarket_research.riskless_frontier_v3_engine import(LP2_MIDTERM_CORE_SLUGS,LP2_TOSSUP_CUBE_SLUG,LP2_TOSSUP_STATE_SLUGS,CalendarOrScalarLadderSpec,LiveMultiSportGame,NbaSubperiodAndExtPropSlate,ScoreConfirmationTracker,TennisMatchSpec,build_lp1_nfl_exact_margin_bundle,build_lp2_house_seats_truth_legs,build_lp2_pending_senate_conditional_groups,build_lp2_senate_seats_truth_legs,build_lp2_tossup_state_implication_groups,detect_cal1_monotonic_boxes,detect_lp2_seat_convert_implication_arbs,detect_multisport_ml_spread_polish_middles,detect_sp4_subperiod_and_ext_prop_boxes,evaluate_cl1_multisport_corridor_clinch_locks,evaluate_cl1_soccer_tree_clinch_locks,evaluate_sp4_subperiod_and_ext_locks,evaluate_ten1_tennis_opportunities,fetch_espn_multisport_board_sync,fetch_espn_nba_full_summary_sync,parse_cal1_monotonic_ladder_event,parse_nba_subperiod_and_ext_props,parse_tennis_retirement_safe_event,_teams_match_fuzzy);from src.polymarket_research.riskless_frontier_v4_engine import(FRONTIER_V4_GRAD8_SLEEVES,AffineGameBundle,CryptoCloseRungSpec,NflPlayerPropSlate,SoccerExactScoreLattice,SubperiodFreezeTracker,detect_cry_inc1_binance_inclusion_boxes,detect_nfl_prp1_boxes,detect_soc2_lattice_boxes_and_converts,detect_sum1_frechet_triangles,evaluate_aff1_frozen_subperiod_opportunities,evaluate_mkr_lock1_post_clinch_rebate_bid,evaluate_nfl_prp1_live_locks,evaluate_soc2_dead_score_no_locks,fetch_espn_nfl_summary_sync,link_and_parse_soc2_exact_score_lattices,parse_affine_game_bundle,parse_binance_terminal_close_event,parse_nfl_player_props_event,scan_soc_corner_dominance_pairs);from src.polymarket_research.detectors_logical_and_specialized import(build_instrument_order_books,detect_all_novel_polymarket_2leg_polytopes,normalize_universe_to_canonical_markets);from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER;from src.polymarket_research.riskless_protocol_v2_expansion import(_a124__scan_frontier_v2_sleeves,_a124_scan_daily_updown_locks,classify_market_rule_dispute_risk,compute_gatling_trajectory_projection,detect_b1_intraday_onetouch_noon_box,detect_d1_telescoping_candle_bridge,detect_dc1_double_chance_1x2_parity,detect_eq1_pyth_equity_dominance_box,detect_halftime_freeze_offset_box,detect_lp_comp1_sports_triangles,detect_mention1_cumulative_ladder_box,detect_nr_m1_dead_seed_fanout,detect_nr4_nr5_optimal_tail_convert,detect_nr6_cross_slate_surjection_box,detect_w_prune1_metar_slate_arb,evaluate_s2_rtds_exact_twap_integrator,passes_uma_bond_dispute_guard,safe_zoneinfo,scan_full_universe_c1_and_ctf_overround,walk_2l_live_clip_with_seed_fallback);from src.polymarket_research.v8_profit_maximization_engines import _a124__scan_frontier_v3_sleeves
def _bind_a124_method(_raw_fn,_pub_name):import types as _types;a=_types.FunctionType(_raw_fn.__code__,globals(),_pub_name,_raw_fn.__defaults__,_raw_fn.__closure__);a.__kwdefaults__=Z1(_raw_fn,'__kwdefaults__',None);a.__annotations__=dict(Z1(_raw_fn,'__annotations__',{})or{});a.__doc__=_raw_fn.__doc__;a.__module__=_raw_fn.__module__;return a
DATA_DIR=PROJECT_ROOT/"data"/"alpha124";DATA_DIR.mkdir(parents=True,exist_ok=True);_DEFAULT_DATA_DIR=DATA_DIR;STATE_FILE=DATA_DIR/"alpha124_shadow_state.json";_DEFAULT_STATE_FILE=STATE_FILE;LEDGER_FILE=DATA_DIR/"alpha124_shadow_ledger.jsonl";_DEFAULT_LEDGER_FILE=LEDGER_FILE;MARKET_TELEMETRY_FILE=DATA_DIR/"alpha124_market_telemetry.jsonl";OPPS_FILE=DATA_DIR/"alpha124_live_opportunities.json";LOG_FILE=DATA_DIR/"alpha124_shadow.log";BACKTEST_CAL_FILE=DATA_DIR/"backtest_alpha_124_results.json";LIVE_POLYMARKET_DIR=PROJECT_ROOT/"data"/"polymarket";SHOCK_TRIGGER_FILE=LIVE_POLYMARKET_DIR/"live_shock_triggers.jsonl";LIVE_ALPHA124_STATE_MIRROR_FILE=LIVE_POLYMARKET_DIR/"alpha124_shadow_state.json";D1_LIVE_CANDIDATES_FILE=LIVE_POLYMARKET_DIR/"d1_live_box_candidates.jsonl";logging.basicConfig(level=logging.INFO,format="[%(asctime)s UTC] [%(levelname)s] [ALPHA-124] %(message)s",datefmt="%Y-%m-%d %H:%M:%S",handlers=[logging.StreamHandler(sys.stdout)]);logger=logging.getLogger("Alpha124Shadow")
def _attach_daemon_log_file_handler():
 LOG_FILE.parent.mkdir(parents=True,exist_ok=True);a=logging.getLogger();b=str(LOG_FILE.resolve())
 for h in a.handlers:
  if Z0(h,logging.FileHandler)and str(Path(h.baseFilename).resolve())==b:return
 c=logging.FileHandler(LOG_FILE,encoding="utf-8");c.setFormatter(logging.Formatter("[%(asctime)s UTC] [%(levelname)s] [ALPHA-124] %(message)s",datefmt="%Y-%m-%d %H:%M:%S"));a.addHandler(c)
GAMMA_URL="https://gamma-api.polymarket.com";CLOB_URL="https://clob.polymarket.com";DATA_API_URL="https://data-api.polymarket.com";CLOB_WS_URL="wss://ws-subscriptions-clob.polymarket.com/ws/market";BINANCE_URL="https://api.binance.com";LOCKED_MAKER_SLEEVES=frozenset({"W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK","BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","SP2_NBA_ENDGAME_LOCK","SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER","S2_RTDS_EXACT_TWAP_INTEGRATOR"});DEPTH_CAPPED_TAKER_SLEEVES=LOCKED_MAKER_SLEEVES|frozenset({"CM_B2_PYTH_SESSION_NO_LOCK","CM_U1_PYTH_CLOSE_LOCK","B4_TOUCHED_BARRIER_WICK_LOCK","TW1_COUNTING_TRUNCATION_AND_BOX","GAS1_AAA_GASOLINE_LOCK","API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK","SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","AFF1_FROZEN_SUBPERIOD_COLLAPSE","SOC2_EXACT_SCORE_2D_LATTICE","NFL_PRP1_MILESTONE_AND_MAX_LOCKS","S2_RTDS_EXACT_TWAP_INTEGRATOR","W_PRUNE1_DEAD_NO_BOND","W_SOLAR1_POST_2351_LOCK"})
try:import orjson as _orjson
except Z5:_orjson=None
CRYPTO_FEE_RATE=.072;QUARANTINED_SHADOW_SLEEVES=frozenset({"M4_SHOCK_STRIKE_CATCHUP","W2_ENSEMBLE_VALUE","W2_MAKER_OVERROUND","M1_SVI_MAKER_SCALP","M2_STRIKE_CONVERGENCE","P1_PREOPEN_MAKER_STRADDLE","B1_CONVEX_TAIL_YES","B4_TOUCHED_BARRIER_WICK_LOCK","S5M_CHAINLINK_SNIPER","ZERO_FEE_MAKER_ANCHOR_BOX"});STRATEGY_EPOCH_MIN_TS={"S2_EXACT_TWAP_LOCK":1793758800.,"MKR_REWARD_LOCKED_CARRY":1.79412e9}
def _is_pre_fix_uma_shock_or_expired_fill(p):
 if not Z0(p,dict):return False
 if bool(p.get("_uma_pre_fix_shock_or_expired")):return True
 g=str(p.get("sleeve")or"")
 if g not in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"):return False
 c=float(p.get("entry_ts")or.0)
 if c<1.79e9:return False
 e=p.get("extra")
 if Z0(e,dict):
  b=float(e.get("expiration_ts")or.0)
  if b>=1.79e9 and c>=b:return True
 if c<1.7943e9:
  a=(p.get("tier_fills")or{}).get("T1000")
  if Z0(a,dict)and a.get("best_ask")is not None:
   d=float(a.get("best_ask")or.0);f=float(a.get("vwap")or p.get("entry_eff_px_t1000")or.99)
   if.0<d<1. and f>=.94 and d<max(.85,f-.05):return True
 return False
def _filter_epoch_closed_positions(sleeve,closed_list):a=STRATEGY_EPOCH_MIN_TS.get(str(sleeve));return[p for p in closed_list if not(a and 1.79e9<=float(p.get("entry_ts")or.0)<a)and not _is_pre_fix_uma_shock_or_expired_fill(p)]
def is_shadow_sleeve_quarantined(sleeve):
 a=str(sleeve or"").strip().upper()
 if a=="S2_EXACT_TWAP_LOCK":
  if"PM_UNQUARANTINE_S2_TWAP_LOCK"in os.environ:return os.environ["PM_UNQUARANTINE_S2_TWAP_LOCK"]!="1"
  if"PM_QUARANTINE_LOSING_SLEEVES"in os.environ:return os.environ["PM_QUARANTINE_LOSING_SLEEVES"]=="1"
  return False
 if a=="B4_TOUCHED_BARRIER_WICK_LOCK"and os.environ.get("PM_UNQUARANTINE_B4_WICK_LOCK")=="1":return False
 return os.getenv("PM_QUARANTINE_LOSING_SLEEVES","1")=="1"and a in QUARANTINED_SHADOW_SLEEVES
FRONTIER_V3_GRAD8_SLEEVES=frozenset({"LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG","SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX","LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX","CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR"});BANKROLL_TICKETS={"T100":{"W1_SOLAR_PEAK_LOCK":15.,"W2_ENSEMBLE_VALUE":10.,"W2_MAKER_OVERROUND":10.,"W3_WEATHER_SLATE_ARB":12.,"B1_CONVEX_TAIL_YES":4.,"B2_BARRIER_NO_LOCK":15.,"B3_BARRIER_MONO_BOX":18.,"M1_SVI_MAKER_SCALP":15.,"M2_STRIKE_CONVERGENCE":15.,"M3_LADDER_MONO_BOX":20.,"M4_SHOCK_STRIKE_CATCHUP":15.,"D1_SAME_ORACLE_DOMINANCE_BOX":20.,"D1_4H_DOMINANCE_BOX":20.,"D1_QUIET_BOOK_BOX":20.,"D1_MAKER_ANCHOR_BOX":18.,"S5M_CHAINLINK_SNIPER":15.,"N1_NEGRISK_CROSS_BOX":20.,"P1_PREOPEN_MAKER_STRADDLE":16.,"U1_DAILY_UPDOWN_LOCK":15.,"C1_BINARY_COMPLETE_SET":20.,"S2_EXACT_TWAP_LOCK":15.,"CM_B3_PYTH_BARRIER_BOX":20.,"CM_B2_PYTH_SESSION_NO_LOCK":15.,"CM_U1_PYTH_CLOSE_LOCK":15.,"B4_TOUCHED_BARRIER_WICK_LOCK":20.,"SP1_NBA_ZERO_FEE_BOX":20.,"NR0_ZERO_FEE_SLATE_ARB":15.,"ZERO_FEE_MAKER_ANCHOR_BOX":18.,"ZF_INTRADAY_MAKER_BOX":18.,"TW1_COUNTING_TRUNCATION_AND_BOX":18.,"FED1_CENTRAL_BANK_LP_BOX":20.,"COND1_MACRO_PARTITION_BOX":20.,"CTF_OVERROUND_MINT_SELL":20.,"D2_12PM_BINANCE_BOX":18.,"GAS1_AAA_GASOLINE_LOCK":15.,"GAS_CROSS_HORIZON_AND_LADDER_R0":15.,"CM_SHOCK_PYTH_CATALYST":15.,"S4H_CHAINLINK_CONVERGENCE":15.,"MKR_REWARD_LOCKED_CARRY":15.,"W1_LOW_TROUGH_LOCK":15.,"SP2_NBA_ENDGAME_LOCK":18.,"BOND1_UMA_RESOLUTION_CARRY":20.,"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX":20.,"NR_CONV_NO_BASKET_ARB":20.,"NR2_CONVERT_NO_SUBSET_ARB":20.,"SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK":18.,"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY":20.,"SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX":20.,"LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX":20.,"API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK":18.,"LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG":20.,"SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION":18.,"CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX":20.,"LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX":20.,"CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH":18.,"TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR":18.,"AFF1_FROZEN_SUBPERIOD_COLLAPSE":18.,"SOC2_EXACT_SCORE_2D_LATTICE":18.,"NFL_PRP1_MILESTONE_AND_MAX_LOCKS":18.,"SUM1_FRECHET_SUM_TRIANGLES":20.,"CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION":20.,"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":18.},"T1000":{"W1_SOLAR_PEAK_LOCK":1e2,"W2_ENSEMBLE_VALUE":50.,"W2_MAKER_OVERROUND":50.,"W3_WEATHER_SLATE_ARB":80.,"B1_CONVEX_TAIL_YES":25.,"B2_BARRIER_NO_LOCK":1e2,"B3_BARRIER_MONO_BOX":120.,"M1_SVI_MAKER_SCALP":1e2,"M2_STRIKE_CONVERGENCE":1e2,"M3_LADDER_MONO_BOX":150.,"M4_SHOCK_STRIKE_CATCHUP":1e2,"D1_SAME_ORACLE_DOMINANCE_BOX":1e2,"D1_4H_DOMINANCE_BOX":1e2,"D1_QUIET_BOOK_BOX":1e2,"D1_MAKER_ANCHOR_BOX":1e2,"S5M_CHAINLINK_SNIPER":1e2,"N1_NEGRISK_CROSS_BOX":150.,"P1_PREOPEN_MAKER_STRADDLE":96.,"U1_DAILY_UPDOWN_LOCK":1e2,"C1_BINARY_COMPLETE_SET":150.,"S2_EXACT_TWAP_LOCK":1e2,"CM_B3_PYTH_BARRIER_BOX":120.,"CM_B2_PYTH_SESSION_NO_LOCK":1e2,"CM_U1_PYTH_CLOSE_LOCK":1e2,"B4_TOUCHED_BARRIER_WICK_LOCK":120.,"SP1_NBA_ZERO_FEE_BOX":120.,"NR0_ZERO_FEE_SLATE_ARB":1e2,"ZERO_FEE_MAKER_ANCHOR_BOX":1e2,"ZF_INTRADAY_MAKER_BOX":110.,"TW1_COUNTING_TRUNCATION_AND_BOX":1e2,"FED1_CENTRAL_BANK_LP_BOX":120.,"COND1_MACRO_PARTITION_BOX":120.,"CTF_OVERROUND_MINT_SELL":120.,"D2_12PM_BINANCE_BOX":1e2,"GAS1_AAA_GASOLINE_LOCK":80.,"GAS_CROSS_HORIZON_AND_LADDER_R0":80.,"CM_SHOCK_PYTH_CATALYST":1e2,"S4H_CHAINLINK_CONVERGENCE":1e2,"MKR_REWARD_LOCKED_CARRY":1e2,"W1_LOW_TROUGH_LOCK":1e2,"SP2_NBA_ENDGAME_LOCK":1e2,"BOND1_UMA_RESOLUTION_CARRY":120.,"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX":120.,"NR_CONV_NO_BASKET_ARB":120.,"NR2_CONVERT_NO_SUBSET_ARB":120.,"SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK":1e2,"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY":120.,"SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX":120.,"LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX":120.,"API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK":1e2,"LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG":120.,"SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION":1e2,"CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX":120.,"LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX":120.,"CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH":1e2,"TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR":1e2,"AFF1_FROZEN_SUBPERIOD_COLLAPSE":110.,"SOC2_EXACT_SCORE_2D_LATTICE":110.,"NFL_PRP1_MILESTONE_AND_MAX_LOCKS":1e2,"SUM1_FRECHET_SUM_TRIANGLES":120.,"CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION":120.,"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":1e2},"T5000":{"W1_SOLAR_PEAK_LOCK":350.,"W2_ENSEMBLE_VALUE":175.,"W2_MAKER_OVERROUND":175.,"W3_WEATHER_SLATE_ARB":250.,"B1_CONVEX_TAIL_YES":75.,"B2_BARRIER_NO_LOCK":350.,"B3_BARRIER_MONO_BOX":4e2,"M1_SVI_MAKER_SCALP":350.,"M2_STRIKE_CONVERGENCE":350.,"M3_LADDER_MONO_BOX":5e2,"M4_SHOCK_STRIKE_CATCHUP":350.,"D1_SAME_ORACLE_DOMINANCE_BOX":3e2,"D1_4H_DOMINANCE_BOX":3e2,"D1_QUIET_BOOK_BOX":3e2,"D1_MAKER_ANCHOR_BOX":3e2,"S5M_CHAINLINK_SNIPER":3e2,"N1_NEGRISK_CROSS_BOX":5e2,"P1_PREOPEN_MAKER_STRADDLE":288.,"U1_DAILY_UPDOWN_LOCK":350.,"C1_BINARY_COMPLETE_SET":5e2,"S2_EXACT_TWAP_LOCK":3e2,"CM_B3_PYTH_BARRIER_BOX":4e2,"CM_B2_PYTH_SESSION_NO_LOCK":350.,"CM_U1_PYTH_CLOSE_LOCK":350.,"B4_TOUCHED_BARRIER_WICK_LOCK":4e2,"SP1_NBA_ZERO_FEE_BOX":4e2,"NR0_ZERO_FEE_SLATE_ARB":3e2,"ZERO_FEE_MAKER_ANCHOR_BOX":350.,"ZF_INTRADAY_MAKER_BOX":350.,"TW1_COUNTING_TRUNCATION_AND_BOX":350.,"FED1_CENTRAL_BANK_LP_BOX":4e2,"COND1_MACRO_PARTITION_BOX":4e2,"CTF_OVERROUND_MINT_SELL":4e2,"D2_12PM_BINANCE_BOX":3e2,"GAS1_AAA_GASOLINE_LOCK":250.,"GAS_CROSS_HORIZON_AND_LADDER_R0":250.,"CM_SHOCK_PYTH_CATALYST":3e2,"S4H_CHAINLINK_CONVERGENCE":3e2,"MKR_REWARD_LOCKED_CARRY":3e2,"W1_LOW_TROUGH_LOCK":350.,"SP2_NBA_ENDGAME_LOCK":350.,"BOND1_UMA_RESOLUTION_CARRY":4e2,"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX":4e2,"NR_CONV_NO_BASKET_ARB":4e2,"NR2_CONVERT_NO_SUBSET_ARB":4e2,"SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK":350.,"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY":4e2,"SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX":4e2,"LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX":4e2,"API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK":350.,"LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG":4e2,"SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION":350.,"CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX":4e2,"LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX":4e2,"CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH":350.,"TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR":350.,"AFF1_FROZEN_SUBPERIOD_COLLAPSE":350.,"SOC2_EXACT_SCORE_2D_LATTICE":350.,"NFL_PRP1_MILESTONE_AND_MAX_LOCKS":350.,"SUM1_FRECHET_SUM_TRIANGLES":4e2,"CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION":4e2,"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":350.}}
for _v2_sl in("S2_RTDS_EXACT_TWAP_INTEGRATOR","D1_TELESCOPING_CANDLE_BRIDGE","B1_INTRADAY_ONETOUCH_NOON_BOX","EQ1_PYTH_EQUITY_DOMINANCE_BOX","DC1_DOUBLE_CHANCE_1X2_PARITY","LP_COMP1_SPORTS_TRIANGLES","HALFTIME_FREEZE_OFFSET_BOX","MENTION1_CUMULATIVE_LADDER_BOX","NR6_CROSS_SLATE_SURJECTION_BOX","NR4_EXHAUSTION_TAIL_YES_CONVERT","NR5_OVERROUND_ALL_YES_SELL","NR4_OPTIMAL_CHANNEL_CONVERT","NR5_LOTTERY_FREEROLL_CONVERT","CTF_OVERROUND_MINT_SELL","C1_BINARY_COMPLETE_SET","W_PRUNE1_METAR_SLATE_ARB","W_PRUNE1_NR0_BASKET","XV_SUBSET_NO_BOX","TAIL_BOUNDARY_001_ARB","BOND3_MULTISOURCE_DEAD_SPLIT","XV_FX_INVARIANT_CAD_USD_BOX","DERIBIT_VERTICAL_SUPER_REP","XV_HALFTIME_FREEZE_CORRIDOR","HEDGED_PRESPLIT_CONV_GUN","YIELD_STACKED_CARRY_BOX","SOC_CORNERS","UFC_POLYTOPE","ESP_BO5_POLYTOPE","CANCEL_ASYM_BOX","POLYTOPE_2LEG","CAL1_RB_N5_CUMULATIVE_BOX","W_PRUNE1_DEAD_NO_BOND","W_SOLAR1_POST_2351_LOCK","C1_SPLIT_AND_SELL_OVERROUND","NR_M1_DEAD_SEED_OVERROUND","WX_HIGH_LOW_NEGRISK_CORRIDOR_R0","V7_MBKT_INTERVAL_PARTITION","V7_FRECHET_POLYTOPE_ARB","V7_POLYTOPE_LP_ARB"):BANKROLL_TICKETS["T100"].setdefault(_v2_sl,20.);BANKROLL_TICKETS["T1000"].setdefault(_v2_sl,110.);BANKROLL_TICKETS["T5000"].setdefault(_v2_sl,350.)
def walk_l2_book_asks(asks_raw,notional_usd,fee_rate,max_slip_cents=.025,min_l1_usd=20.,min_fill_ratio=.98,max_ask_px=.98,fee_exponent=1.):
 i=sorted([(float(a["price"]),float(a["size"]))for a in asks_raw if float(a.get("price",0))>0 and float(a.get("size",0))>0],key=lambda x:x[0])
 if not i:return{"filled":False,"reason":"EMPTY_ASK_BOOK","best_ask":1.}
 b=i[0][0];e=round(b*i[0][1],2)
 if e<min_l1_usd:return{"filled":False,"reason":"THIN_L1_DEPTH","best_ask":b,"l1_usd":e}
 o=notional_usd;d=.0;c=.0;h=0;f=b
 for p,q in i:
  if p>b+max_slip_cents or p>=max_ask_px:break
  k=p*q;h+=1;f=p;l=min(o,k);c+=l/p;d+=l;o-=l
  if o<=1e-6:break
 if d<notional_usd*min_fill_ratio or c<=0:return{"filled":False,"reason":"INSUFFICIENT_DEPTH","best_ask":b,"l1_usd":e}
 j=d/c;n=fee_rate*((j*(1.-j))**fee_exponent)if fee_rate>0 else.0;g=c*n;m=(d+g)/c;return{"filled":True,"best_ask":round(b,4),"worst_px":round(f,4),"vwap":round(j,4),"eff_px":round(m,4),"slip_cents":round((j-b)*1e2,2),"spent_usd":round(d,2),"fee_usd":round(g,4),"shares":round(c,4),"fill_ratio":round(d/notional_usd,4),"l1_usd":e,"levels":h}
def walk_l2_book_asks_depth_capped(asks_raw,target_notional_usd,min_notional_usd,fee_rate=.0,max_slip_cents=.025,min_l1_usd=15.,max_ask_px=.98,fee_exponent=1.):
 g=walk_l2_book_asks(asks_raw,target_notional_usd,fee_rate=fee_rate,max_slip_cents=max_slip_cents,min_l1_usd=min_l1_usd,max_ask_px=max_ask_px,fee_exponent=fee_exponent)
 if g.get("filled")or g.get("reason")!="INSUFFICIENT_DEPTH":return g
 f=sorted([(float(a["price"]),float(a["size"]))for a in asks_raw if float(a.get("price",0))>0 and float(a.get("size",0))>0],key=lambda x:x[0])
 if not f:return g
 e=f[0][0];d=sum(h*i for h,i in f if h<=e+max_slip_cents and h<max_ask_px)
 if d<min_notional_usd:return g
 c=min(target_notional_usd,d);b=walk_l2_book_asks(asks_raw,c,fee_rate=fee_rate,max_slip_cents=max_slip_cents,min_l1_usd=min_l1_usd,min_fill_ratio=.98,max_ask_px=max_ask_px,fee_exponent=fee_exponent)
 if b.get("filled"):b["fill_ratio"]=round(float(b["spent_usd"])/max(.01,target_notional_usd),4);b["depth_capped"]=c<target_notional_usd*.98
 return b
def extract_best_bid(bids_raw):
 a=sorted([(float(b["price"]),float(b["size"]))for b in bids_raw if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0])
 if not a:return.0,.0
 return round(a[0][0],4),round(a[0][0]*a[0][1],2)
class _LazyWsBooksDict(dict):
 def __init__(self,owner):super().__init__();self._owner=owner;self._dirty={}
 def mark_dirty(a,asset_id,ts):
  a._dirty[asset_id]=ts
  if not dict.__contains__(a,asset_id):dict.__setitem__(a,asset_id,(ts,{"asset_id":asset_id,"bids":[],"asks":[]}))
 def _materialize(b,key):
  c=b._dirty.pop(key,None)
  if c is not None:
   a=b._owner._ws_raw_levels.get(key)
   if a is not None:b._owner._rebuild_ws_book_dict(key,a[0],a[1],c)
 def get(self,key,default=None):
  if key in self._dirty:self._materialize(key)
  return super().get(key,default)
 def __getitem__(self,key):
  if key in self._dirty:self._materialize(key)
  return super().__getitem__(key)
 def __setitem__(self,key,value):self._dirty.pop(key,None);super().__setitem__(key,value)
 def pop(self,key,*args):self._dirty.pop(key,None);return super().pop(key,*args)
 def clear(self):self._dirty.clear();super().clear()
class Alpha124ShadowDaemon:
 def __init__(b,single_scan=False,riskless_bridge_only=False):
  b.single_scan=single_scan;b.riskless_bridge_only=bool(riskless_bridge_only or os.environ.get("PM_RISKLESS_BRIDGE_ONLY")=="1");b.session=None;b.started_at=datetime.now(timezone.utc).isoformat();b.weather_sigma_c=1.05;b.barrier_wick_mult=1.12;b._load_calibration();b.spots={};b.spot_hist={a:collections.deque(maxlen=600)for a in(*DOMINANCE_ASSETS,*METAL_DOMINANCE_ASSETS)};b.usd_spot_hist={a:collections.deque(maxlen=400)for a in(*DOMINANCE_ASSETS,*METAL_DOMINANCE_ASSETS)};b.usd_direct_flags={};b.weather_events={};b.barrier_rungs={};b.strike_ladders={};b.negrisk_ladders={};b.daily_updown_markets={};b.pyth_daily_markets={};b.pyth_barrier_rungs={};b.pyth_close_ladders={};b.nba_games={};b.multi_sport_games={};b.negrisk_convert_slates={};b.live_nba_board=[];b.uma_proposed_markets={};b.uma_onchain_cache={};b.bond2_onchain_cache={};b.nba_prop_slates={};b.nba_boxscore_cache={};b.nba_subperiod_slates={};b.nba_ext_summary_cache={};b.soccer_trees={};b.lp1_bop_legs=[];b.lp1_nba_em_bundles={};b.esports_bo3_specs={};b.lp2_implication_groups=[];b.lp2_events_by_slug={};b.cal1_ladders={};b.lp1_nfl_em_bundles={};b.multisport_raw_events={};b.tennis_specs={};b.score_confirm_tracker=ScoreConfirmationTracker();b.live_multisport_boards={};b.aff1_bundles={};b.soc2_lattices={};b.nfl_prop_slates={};b.binance_close_rungs=[];b.subperiod_freeze_tracker=SubperiodFreezeTracker();b.nfl_summary_cache={};b.negrisk_zero_slates={};b.counting_slates={};b.fomc_truth_legs=[];b.zerofee_general_binaries=[];b.oil_senate_truth_legs=[];b.gas_events_raw={};b.hourly_12pm_markets={};b.s4h_candles={};b.pending_zero_fee_maker_anchors={};b.prev_pyth_spots={};b.pyth_intraday_cache={};b.dominance_pairs={};b.dominance_4h_pairs={};b.twap_candles={};b.s5m_candles={};b.preopen_15m_candles={};b.pending_preopen_straddles={};b.pending_maker_anchors={};b.chainlink_open_cache={};b.daily_open_cache={};b.metar_cache={};b.taf_cache={};b.ensemble_cache={};b.barrier_ext_cache={};b._last_w3_slate_chk_ts={};b._last_trade_tape_chk_ts={};b._open_meteo_sem=asyncio.Semaphore(2);b.last_discovery_ts=.0;b.last_weather_scan_ts=.0;b.last_crypto_mid_scan_ts=.0;b.last_tradfi_sports_scan_ts=.0;b.last_nba_endgame_scan_ts=.0;b.last_espn_board_ts=.0;b.last_uma_discovery_ts=.0;b.last_uma_bond_scan_ts=.0;b.last_dominance_discovery_ts=.0;b.last_4h_discovery_ts=.0;b.last_twap_discovery_ts=.0;b.last_s5m_discovery_ts=.0;b.last_preopen_discovery_ts=.0;b.last_usd_sample_ts=.0;b.cached_mid_opps=[];b.cached_weather_opps=[];b.cached_tradfi_sports_opps=[];b.cached_uma_bond_opps=[];b.cached_nba_endgame_opps=[];b.cached_shock_opps=[];b.cycle_count=0
  try:b._shock_file_offset=SHOCK_TRIGGER_FILE.stat().st_size if SHOCK_TRIGGER_FILE.exists()else 0
  except Z5:b._shock_file_offset=0
  b._seen_shock_ids=collections.deque(maxlen=256);b._last_m4_shock_ts_by_asset={};b._last_any_shock_ts_by_asset={};b._last_d1_live_emit_ts={};b._live_bridge_emits_total=0;b._live_bridge_emits_by_sleeve={};b._live_bridge_last_emit_ts=.0;b._bg_discovery_task=None;b._bg_weather_task=None;b._bg_mid_task=None;b._bg_tradfi_task=None;b._bg_uma_task=None;b._bg_nba_task=None;b._ws_books=_LazyWsBooksDict(b);b._ws_raw_levels={};b._ws_subscribed_tokens=set();b._ws_rest_seeded=set();b._ws_d1_priority_tokens=set();b._ws_nr_priority_tokens=set();b._ws_shard_tokens={};b._ws_shard_last_rx_ts={};b._ws_last_reconciled_ts={};b._rest_books_cache={};b._rest_empty_books_ts={};b._instant_arb_cooldown_until={};b._bg_chainlink_ws_task=None;b._chainlink_ws=(PolymarketChainlinkLiveStream(on_tick=b._on_chainlink_ws_tick)if(not b.single_scan and PolymarketChainlinkLiveStream is not None)else None);b._ws_d1_wakeup=asyncio.Event();b._ws_nr_wakeup=asyncio.Event();b._bg_clob_ws_task=None;b._strike_fail_backoff_ts={};b._sp4_confirm_tracker={};b._last_telem_ts_by_key={};b._last_telem_sig_by_key={};b.open_positions={};b.pending_maker_orders={};b.closed_positions=[];b._pre_tail_closed_rollups={"by_sleeve":{},"by_d1_asset":{}};b.entered_keys=set();b.inflight_keys=set();b.top_opportunities=[];b._hydrate_state()
 def is_sleeve_grad8_ready(f,sleeve):
  from src.polymarket_research.riskless_protocol_v2_expansion import(get_alpha124_sleeve_rollup as e,is_alpha124_strict_r1_blocked as d);l=Z1(GLOBAL_GOVERNANCE_MANAGER,"snapshot",None)or{};a=str(sleeve or"").strip().upper()
  if is_shadow_sleeve_quarantined(a)or d(a,l):return False
  m=a.startswith("D1_");b=[p for p in _filter_epoch_closed_positions(a,[p for p in f.closed_positions if str(p.get("sleeve")or"").strip().upper()==a])if not(m and p.get("status")!="MAKER_ANCHOR_UNHEDGED_SCRATCH"and float(p.get("entry_eff_px_t1000")or 1.)<.9)];_,r,s,_,n,_,i,_=e(f,a);h=r+len(b);o=s+sum(1 for p in b if p.get("won"));j=h-o;c=f.__dict__.setdefault("_grad8_promoted_logged",set())
  if j>0:
   if a in c:c.discard(a);logger.warning(f"🛑 [GRAD8 AUTO-PROMOTION REVOKED] {a}: {o}/{h} ({j} loss) — live IPC bridge DISARMED.")
   return False
  if h<8:g=(Z1(f,"_hydrated_by_sleeve_snapshot",None)or{}).get(a);return bool(h==0 and not Z1(f,"_ledger_hydrated_clean",True)and Z0(g,dict)and g.get("grad8_live_promoted")and int(g.get("closed")or 0)>=8 and int(g.get("losses")or 0)==0 and round(float(g.get("realized_pnl_t1000_usd")or.0),2)>.0 and round(float(g.get("legging_adjusted_pnl_t1000_usd")or.0),2)>.0)
  k=n+sum(float(p.get("tier_pnls_usd",{}).get("T1000",.0))for p in b);q=i+sum(float(p.get("legging_adjusted_tier_pnls_usd",p.get("tier_pnls_usd",{})).get("T1000",.0))for p in b)
  if round(k,2)<=.0 or round(q,2)<=.0:return False
  if a not in c:
   c.add(a);logger.info(f"🚀 [GRAD8 AUTO-PROMOTED -> LIVE] {a}: {o}/{h} wins (100.0% WR, T1000=+${k:.2f}) — live IPC bridge ARMED!")
   if STATE_FILE==(DATA_DIR/"alpha124_shadow_state.json")or LIVE_ALPHA124_STATE_MIRROR_FILE!=(LIVE_POLYMARKET_DIR/"alpha124_shadow_state.json"):
    try:f.write_state_files(f.top_opportunities)
    except Z5:pass
  return True
 def _can_emit_zero_loss_math_live(e,sleeve,close_ts,now_ts,*,p_model=1.,parent=""):
  from src.polymarket_research.riskless_protocol_v2_expansion import get_alpha124_sleeve_rollup as d,is_alpha124_strict_r1_blocked as c
  if parent and not e._can_emit_zero_loss_math_live(parent,close_ts,now_ts,p_model=p_model):return False
  h=Z1(GLOBAL_GOVERNANCE_MANAGER,"snapshot",None)or{};b=str(sleeve or"").strip().upper()
  if c(b,h):return False
  g={str(x).strip().upper()for x in((h.get("riskless_boxes")or{}).get("paused_riskless_sleeves")or())}
  if is_shadow_sleeve_quarantined(b)or b in g:return False
  if bool((h.get("directional")or{}).get("riskless_only_mode",True))and b in{"GAS1_AAA_GASOLINE_LOCK","W_PRUNE1_DEAD_NO_BOND","W_PRUNE1_NR0_BASKET","SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK","W1_SOLAR_PEAK_LOCK"}:return False
  if e.is_sleeve_grad8_ready(b):return True
  if e.single_scan or("fetch_json"in e.__dict__):return False
  f=604800. if b in{"C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET","XV_SUBSET_NO_2LEG_BOX","NR2_CONVERT_NO_SUBSET_ARB","COND1_MACRO_PARTITION_BOX","FED1_CENTRAL_BANK_LP_BOX","LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX","LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX","LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX","CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION","DC1_DOUBLE_CHANCE_1X2_PARITY","LP_COMP1_SPORTS_TRIANGLES","MENTION1_CUMULATIVE_LADDER_BOX","B3_BARRIER_MONO_BOX","GAS_CROSS_HORIZON_AND_LADDER_R0","WX_HIGH_LOW_NEGRISK_CORRIDOR_R0","V7_MBKT_INTERVAL_PARTITION","V7_FRECHET_POLYTOPE_ARB","V7_POLYTOPE_LP_ARB"}else 129600.
  if b=="SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"and float(p_model)<.9999:return False
  if float(p_model)<.998 or not(.0<(float(close_ts)-float(now_ts))<=f):return False
  _,i,j,*_=d(e,b)
  if(i-j)>0 or any(not p.get("won")for p in _filter_epoch_closed_positions(b,[p for p in e.closed_positions if str(p.get("sleeve")or"").strip().upper()==b])):return False
  a={"C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET","D1_SAME_ORACLE_DOMINANCE_BOX","XV_SUBSET_NO_2LEG_BOX","NR2_CONVERT_NO_SUBSET_ARB","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX","COND1_MACRO_PARTITION_BOX","FED1_CENTRAL_BANK_LP_BOX","LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX","NR_M1_COMPLETE_NEGATIVE_RISK","NR2_MUTUALLY_EXCLUSIVE_NO_PAIRS","NR_CONV_YES_BUNDLE_NO_ARBITRAGE","N1_NEGRISK_CROSS_BOX","LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG","LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX","LP1_MULTI_SPORT_SPREAD_AND_TOTAL_LADDER_BOX","CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION","DC1_DOUBLE_CHANCE_1X2_PARITY","LP_COMP1_SPORTS_TRIANGLES","MENTION1_CUMULATIVE_LADDER_BOX","SP1_SYNTHETIC_NO_LOCK","SP3_REGULATION_YES_NO_COMPLETE_SET","SP1_NBA_ZERO_FEE_BOX","SP3_SPORTS_CORRIDOR_DOMINANCE_BOX","SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","AFF1_FROZEN_SUBPERIOD_COLLAPSE","TW1_COUNTING_TRUNCATION_AND_BOX","B3_BARRIER_MONO_BOX","GAS_CROSS_HORIZON_AND_LADDER_R0","WX_HIGH_LOW_NEGRISK_CORRIDOR_R0","V7_MBKT_INTERVAL_PARTITION","V7_FRECHET_POLYTOPE_ARB","V7_POLYTOPE_LP_ARB"};return(b in a)or e.is_sleeve_grad8_ready("D1_SAME_ORACLE_DOMINANCE_BOX")
 def _try_acquire_keys(b,*keys):
  a=[str(k)for k in keys if k]
  if not a:return[]
  for k in a:
   if k in b.entered_keys or k in b.inflight_keys:return[]
  for k in a:b.inflight_keys.add(k)
  return a
 def _release_inflight_keys(self,keys):
  for k in keys:self.inflight_keys.discard(k)
 _CACHED_LIBC_HANDLE:Any=None;_LAST_MALLOC_TRIM_MONO:float=.0
 @classmethod
 def _release_unused_heap_memory(b):
  import gc as _gc;import threading as _threading;_gc.collect()
  if _threading.active_count()>1:return False
  if os.name!="nt":
   a=time.monotonic()
   if b._LAST_MALLOC_TRIM_MONO>.0 and(a-b._LAST_MALLOC_TRIM_MONO)<6e2:return False
   try:
    import ctypes
    if b._CACHED_LIBC_HANDLE is None:b._CACHED_LIBC_HANDLE=ctypes.CDLL("libc.so.6")
    b._LAST_MALLOC_TRIM_MONO=a;return bool(b._CACHED_LIBC_HANDLE.malloc_trim(0))
   except Z5:return False
  return True
 def _unchanged_tob_skip(e,cache_key,bk_a,bk_b=None,now_ts=None,*,ttl_sec=15.):
  if not Z1(e,"riskless_bridge_only",False)or e.single_scan:return False
  d=float(time.time()if now_ts is None else now_ts);a=e.__dict__.setdefault("_tob_eval_sig_cache",{})
  def c(bk):
   if not Z0(bk,Mapping):return(.0,1.,.0,.0)
   m,k=extract_best_bid(bk.get("bids")or[]);l,j=e._best_ask_sz(bk);return(round(m,4),round(l,4),round(k,0),round(j,0))
  h=(c(bk_a),c(bk_b)if bk_b is not None else None);f=a.get(cache_key)
  if f is not None and f[1]==h and(d-float(f[0]))<float(ttl_sec):return True
  if len(a)>=4096:
   g=d-max(float(ttl_sec)*2.,30.);b=[k for k,v in a.items()if float(v[0])<g]
   for i in b[:2048]:a.pop(i,None)
   if len(a)>=4096:
    for i in list(a.keys())[:1024]:a.pop(i,None)
  a[cache_key]=(d,h);return False
 @staticmethod
 def _slim_raw_gamma_event(ev,keep_polytope_text=False):
  if not Z0(ev,dict):return{}
  d={"image","icon","featuredImage","headerImage","series","chats","cyom","templates","collections","categories","events"};b={"image","icon","twitterCardImage","events","categories"}
  if not keep_polytope_text:d.update({"description","tags"});b.update({"description","tags"})
  e={}
  for k,v in ev.items():
   if k in d:continue
   if k=="description"and Z0(v,str)and len(v)>1200:e[k]=v[:1200]
   elif k=="tags"and Z0(v,list)and len(v)>16:e[k]=v[:16]
   else:e[k]=v
  c=ev.get("markets")
  if Z0(c,list):
   a=[]
   for m in c:
    if not Z0(m,dict):continue
    h={}
    for g,f in m.items():
     if g in b:continue
     if g=="description"and Z0(f,str)and len(f)>1200:h[g]=f[:1200]
     elif g=="tags"and Z0(f,list)and len(f)>16:h[g]=f[:16]
     else:h[g]=f
    a.append(h)
   e["markets"]=a
  return e
 @staticmethod
 def _extract_gamma_daily_reward_pool(m):
  if not Z0(m,Mapping):return None
  b=m.get("rewardsDailyRate")
  if b is not None:
   try:return float(b)
   except(Z7,Z6):pass
  a=m.get("clobRewards")
  if Z0(a,list)and a:
   d=.0;c=False
   for e in a:
    if Z0(e,Mapping)and e.get("rewardsDailyRate")is not None:
     try:d+=float(e["rewardsDailyRate"]);c=True
     except(Z7,Z6):continue
   if c:return d
  return None
 @staticmethod
 def _strip_gamma_bloat_inplace(ev_obj):
  if not Z0(ev_obj,dict):return
  for c in("chats","clobRewards","image","icon","twitterCardImage","featuredImage","imageOptimized","iconOptimized","featuredImageOptimized","series","seriesEvents","collections","subEvents","commentCount"):ev_obj.pop(c,None)
  b=ev_obj.get("markets")
  if Z0(b,list):
   for a in b:
    if Z0(a,dict):
     for d in("events","chats","clobRewards","image","icon","twitterCardImage","featuredImage","imageOptimized","iconOptimized","featuredImageOptimized","tags"):a.pop(d,None)
 @staticmethod
 def _slim_rest_book(bk,max_levels=16):
  if not Z0(bk,dict):return{}
  d=bk.get("bids");c=bk.get("asks");b=Z0(d,list)and len(d)>max_levels;a=Z0(c,list)and len(c)>max_levels
  if not b and not a:return bk
  g=dict(bk)
  if b:
   f=[]
   for r in d:
    if Z0(r,dict):
     try:
      h=float(r.get("price",.0)or.0);i=float(r.get("size",.0)or.0)
      if h>.0 and i>.0:f.append((h,r))
     except Z5:continue
   f.sort(key=lambda kv:-kv[0]);g["bids"]=[r for _,r in f[:max_levels]]
  if a:
   e=[]
   for r in c:
    if Z0(r,dict):
     try:
      h=float(r.get("price",.0)or.0);i=float(r.get("size",.0)or.0)
      if h>.0 and i>.0:e.append((h,r))
     except Z5:continue
   e.sort(key=lambda kv:kv[0]);g["asks"]=[r for _,r in e[:max_levels]]
  return g
 def _evict_stale_caches(a,now_ts=None):
  I=float(now_ts if now_ts is not None else time.time());y=0;b=0;j=set(a._ws_subscribed_tokens or())
  for p in(*a.open_positions.values(),*a.pending_maker_orders.values(),*a.pending_maker_anchors.values(),*a.pending_zero_fee_maker_anchors.values()):
   for aA in("token_id","opp_token_id","anchor_token_id","hedge_token_id"):
    tv=p.get(aA)or(p.get("extra")or{}).get(aA)
    if tv:j.add(str(tv))
  if j:
   for n in[t for t in list(a._ws_raw_levels.keys())if t not in j]:a._ws_raw_levels.pop(n,None);a._ws_books.pop(n,None);a._ws_rest_seeded.discard(n);a.__dict__.get("_ws_last_reconciled_ts",{}).pop(n,None);y+=1
   for n in[t for t in list(dict.keys(a._ws_books))if t not in j]:a._ws_books.pop(n,None);a._ws_rest_seeded.discard(n);a.__dict__.get("_ws_last_reconciled_ts",{}).pop(n,None);y+=1
  else:
   for n,S in list(a._ws_books.items()):
    if not Z0(S,tuple)or(I-float(S[0]or.0))>1800.:a._ws_books.pop(n,None);a._ws_raw_levels.pop(n,None);a._ws_rest_seeded.discard(n);a.__dict__.get("_ws_last_reconciled_ts",{}).pop(n,None);y+=1
  g=12
  for az in list(a._ws_raw_levels.keys()):
   C=a._ws_raw_levels.get(az)
   if not Z0(C,tuple)or len(C)!=2:a._ws_raw_levels.pop(az,None);y+=1;continue
   H,G=C
   if Z0(H,dict)and len(H)>g:am=sorted(((float(p),float(s))for p,s in H.items()if float(p)>.0 and float(s)>.0),key=lambda kv:-kv[0])[:g];b+=len(H)-len(am);H.clear();H.update(am)
   if Z0(G,dict)and len(G)>g:al=sorted(((float(p),float(s))for p,s in G.items()if float(p)>.0 and float(s)>.0),key=lambda kv:kv[0])[:g];b+=len(G)-len(al);G.clear();G.update(al)
  d=a.__dict__.get("_rest_books_cache")
  if Z0(d,dict):
   for aw,P in list(d.items()):
    if not Z0(P,tuple)or(I-float(P[0]or.0))>60.:d.pop(aw,None);b+=1
    elif Z0(P[1],dict)and(len(P[1].get("bids")or())>16 or len(P[1].get("asks")or())>16):d[aw]=(P[0],a._slim_rest_book(P[1],max_levels=16))
   if len(d)>384:
    av=sorted(d.items(),key=lambda kv:float(kv[1][0]or.0)if Z0(kv[1],tuple)and kv[1]else.0)
    for ae,_ in av[:len(d)-384]:d.pop(ae,None);b+=1
  x=a.__dict__.get("_rest_empty_books_ts")
  if Z0(x,dict):
   for aI,aD in list(x.items()):
    if(I-float(aD or.0))>120.:x.pop(aI,None);b+=1
  m=a.__dict__.get("_token_tick_boundary_ts")
  if Z0(m,dict):
   for ab,aE in list(m.items()):
    if(I-float(aE or.0))>1800. and ab not in j:m.pop(ab,None);b+=1
  u=a.__dict__.get("_token_tick_sizes")
  if Z0(u,dict)and len(u)>2500:
   for ap in list(u.keys()):
    if len(u)<=2500:break
    if ap not in j and(not Z0(m,dict)or ap not in m):u.pop(ap,None);b+=1
  q=a.__dict__.get("_ws_last_reconciled_ts")
  if Z0(q,dict)and len(q)>2000:
   for ax,aC in list(q.items()):
    if ax not in j and(I-float(aC or.0))>6e2:q.pop(ax,None);b+=1
  e=a.__dict__.get("_ws_dead_q_by_event")
  if Z0(e,dict)and e:
   J=set((Z1(a,"negrisk_convert_slates",None)or{}).keys())
   for D in list(e.keys()):
    if D not in J:e.pop(D,None);b+=1
  for ad,af in(("_zf_maker_cooldown_until",1800.),("_anti_box_warn_ts",3600.),("_strike_fail_log_ts",3600.)):
   M=a.__dict__.get(ad)
   if Z0(M,dict):
    for aR,aM in list(M.items()):
     if(I-float(aM or.0))>af:M.pop(aR,None);b+=1
  for ah in(a.uma_onchain_cache,a.bond2_onchain_cache,a.nba_boxscore_cache,a.nba_ext_summary_cache,a.nfl_summary_cache,a.pyth_intraday_cache,a.metar_cache,a.taf_cache,a.ensemble_cache,a.barrier_ext_cache):
   for aQ,aF in list(ah.items()):
    if Z0(aF,tuple)and len(aF)>=1 and(I-float(aF[0]or.0))>3600.:ah.pop(aQ,None);b+=1
  for aj in(a.chainlink_open_cache,a.daily_open_cache):
   for aS,aG in list(aj.items()):
    if Z0(aG,tuple)and len(aG)>=1 and.0<float(aG[0]or.0)<(I-7200.):aj.pop(aS,None);b+=1
  for Z,ag in((a._instant_arb_cooldown_until,6e2),(a._last_d1_live_emit_ts,3600.),(a._strike_fail_backoff_ts,3600.),(a._last_w3_slate_chk_ts,3600.),(a._last_trade_tape_chk_ts,3600.),(a._last_telem_ts_by_key,3600.)):
   for aT,aN in list(Z.items()):
    if(I-float(aN or.0))>ag:Z.pop(aT,None);b+=1
  for ai in list(a._last_telem_sig_by_key.keys()):
   if ai not in a._last_telem_ts_by_key:a._last_telem_sig_by_key.pop(ai,None)
  if len(a.closed_positions)>50:
   for X in range(len(a.closed_positions)-50):
    E=a.closed_positions[X]
    if Z0(E,dict)and("title"in E or"tier_fills"in E or len(E)>13):a.closed_positions[X]=a._slim_closed_position_record(E);b+=1
  O=a.__dict__.get("_pending_v6_maker_asks")
  if Z0(O,dict):
   for aL,ak in list(O.items()):
    K=float(ak.get("posted_ts")or.0)if Z0(ak,dict)else.0
    if K<=.0 or(I-K)>3e2:O.pop(aL,None);b+=1
  def c(obj,*,agg_min=False):
   if Z0(obj,Mapping):
    for kf in("end_ts","close_ts","window_end_ts","endTs"):
     v=obj.get(kf)
     if v is not None:
      try:return float(v)
      except Z5:pass
    aU=obj.get("rungs")
    if Z0(aU,(list,tuple))and aU:p=[t for t in(c(r,agg_min=agg_min)for r in aU)if t>.0];return(min(p)if agg_min else max(p))if p else.0
    return.0
   if Z0(obj,(list,tuple)):p=[t for t in(c(r,agg_min=agg_min)for r in obj)if t>.0];return(min(p)if agg_min else max(p))if p else.0
   for aV in("end_ts","close_ts","window_end_ts"):
    v=Z1(obj,aV,None)
    if v is not None:
     try:return float(v)
     except Z5:pass
   s=Z1(obj,"rungs",None)
   if Z0(s,(list,tuple))and s:p=[t for t in(c(r,agg_min=agg_min)for r in s)if t>.0];return(min(p)if agg_min else max(p))if p else.0
   return.0
  h=I-180.
  for F,R in((a.barrier_rungs,False),(a.twap_candles,False),(a.s5m_candles,False),(a.dominance_pairs,True),(Z1(a,"dominance_4h_pairs",None),True),(Z1(a,"preopen_15m_candles",None),False),(a.strike_ladders,False),(a.negrisk_ladders,False),(a.cal1_ladders,False),(Z1(a,"daily_updown_markets",None),False),(Z1(a,"pyth_daily_markets",None),False),(Z1(a,"pyth_barrier_rungs",None),False),(Z1(a,"pyth_close_ladders",None),False),(Z1(a,"hourly_12pm_markets",None),False),(Z1(a,"negrisk_convert_slates",None),False),(Z1(a,"negrisk_zero_slates",None),False),(Z1(a,"counting_slates",None),False),(Z1(a,"soccer_trees",None),False),(Z1(a,"soc2_lattices",None),False),(Z1(a,"aff1_bundles",None),False),(Z1(a,"nba_games",None),False),(Z1(a,"nba_prop_slates",None),False),(Z1(a,"nba_subperiod_slates",None),False),(Z1(a,"lp1_nba_em_bundles",None),False),(Z1(a,"lp1_nfl_em_bundles",None),False),(Z1(a,"nfl_prop_slates",None),False),(Z1(a,"multi_sport_games",None),False),(Z1(a,"tennis_specs",None),False),(Z1(a,"esports_bo3_specs",None),False)):
   if Z0(F,dict):
    for aJ,aO in list(F.items()):
     Y=c(aO,agg_min=R)
     if Y>.0 and Y<h:F.pop(aJ,None);b+=1
  if Z0(e,dict)and e:
   B=set((Z1(a,"negrisk_convert_slates",None)or{}).keys())
   for D in list(e.keys()):
    if D not in B:e.pop(D,None);b+=1
  o=Z1(a,"binance_close_rungs",None)
  if Z0(o,list)and o:Q=[r_bc for r_bc in o if not(.0<c(r_bc)<h)];b+=len(o)-len(Q);a.binance_close_rungs=Q[:400]
  l=a.__dict__.get("_bridged_native_pos_ids")
  if Z0(l,set)and len(l)>1000:A=set(a.open_positions.keys())|{str(p.get("position_id")or"")for p in a.closed_positions[-400:]if Z0(p,Mapping)};b+=max(0,len(l)-len(l&A));l.intersection_update(A)
  f=a.__dict__.get("_strike_source")
  if Z0(f,dict)and len(f)>1500:
   for aK in list(f.keys())[:len(f)-1000]:f.pop(aK,None);b+=1
  z=a.__dict__.get("_deribit_usdc_cache")
  if Z0(z,dict):
   for aH,at in list(z.items()):
    if Z0(at,tuple)and len(at)>=1 and(I-float(at[0]or.0))>3e2:z.pop(aH,None);b+=1
  i=a.__dict__.get("_mention_ladders")
  if Z0(i,list)and i:
   N=[ml for ml in i if not(.0<c(ml)<h)]
   for ml in N:
    if Z0(ml,Mapping):
     for ar in(ml.get("rungs")or()):
      if Z0(ar,dict):ar.pop("bk_yes",None);ar.pop("bk_no",None)
   b+=len(i)-len(N);a.__dict__["_mention_ladders"]=N[:120]
  if Z0(a.uma_proposed_markets,dict):
   for aq,aP in list(a.uma_proposed_markets.items()):
    aa=c(aP)
    if aa>.0 and aa<h:a.uma_proposed_markets.pop(aq,None);b+=1
   if len(a.uma_proposed_markets)>600:
    V=len(a.uma_proposed_markets)-600
    for aq in list(a.uma_proposed_markets.keys())[:V]:a.uma_proposed_markets.pop(aq,None);b+=1
  if Z0(a.zerofee_general_binaries,list)and a.zerofee_general_binaries:
   w=[row_zf for row_zf in a.zerofee_general_binaries if not(.0<c(row_zf)<h)];b+=len(a.zerofee_general_binaries)-len(w)
   if len(w)>800:b+=len(w)-800;w=w[:800]
   a.zerofee_general_binaries=w;a.__dict__["_ws_reactive_bin_metas"]=list(w[:200])
  k=a.__dict__.get("_tob_eval_sig_cache")
  if Z0(k,dict)and k:
   for ab,aB in list(k.items()):
    if(I-float(aB[0]if Z0(aB,tuple)else.0))>120.:k.pop(ab,None);b+=1
  if Z0(a.lp2_events_by_slug,dict):
   for an,au in list(a.lp2_events_by_slug.items()):
    if Z0(au,Mapping)and(au.get("closed")or(.0<c(au)<h)):a.lp2_events_by_slug.pop(an,None);b+=1
   if len(a.lp2_events_by_slug)>400:
    T=len(a.lp2_events_by_slug)-400
    for an in list(a.lp2_events_by_slug.keys())[:T]:a.lp2_events_by_slug.pop(an,None);b+=1
  if Z0(a.multisport_raw_events,dict):
   for ao,ac in list(a.multisport_raw_events.items()):
    W=ac[1]if Z0(ac,tuple)and len(ac)>=2 else ac
    if Z0(W,Mapping)and(W.get("closed")or(.0<c(W)<h)):a.multisport_raw_events.pop(ao,None);b+=1
   if len(a.multisport_raw_events)>72:
    U=len(a.multisport_raw_events)-72
    for ao in list(a.multisport_raw_events.keys())[:U]:a.multisport_raw_events.pop(ao,None);b+=1
  if len(a.entered_keys)>4000:
   L=set(a.open_positions.keys())|set(a.pending_maker_orders.keys())|set(a.pending_maker_anchors.keys())|set(a.pending_zero_fee_maker_anchors.keys())|set(a.inflight_keys)
   for ay in a.closed_positions[-2500:]:
    for kf in("dedupe_key","position_id","event_dedupe_key"):
     kv=ay.get(kf)or(ay.get("extra")or{}).get(kf)
     if kv:L.add(str(kv))
   a.entered_keys.intersection_update(L)
  a._release_unused_heap_memory();return{"evicted_books":y,"evicted_cache_entries":b}
 def _record_market_telemetry(a,key,min_interval_sec,payload,now_ts=None,sig=None,unchanged_heartbeat_sec=6e2):
  if Z1(a,"riskless_bridge_only",False):return
  e=float(now_ts if now_ts is not None else time.time());d=float(a._last_telem_ts_by_key.get(key)or.0)
  if(e-d)<min_interval_sec:return
  if sig is not None and a._last_telem_sig_by_key.get(key)==sig and(e-d)<unchanged_heartbeat_sec:return
  a._last_telem_ts_by_key[key]=e
  if sig is not None:a._last_telem_sig_by_key[key]=sig
  if len(a._last_telem_ts_by_key)>5000:
   for c,g in list(a._last_telem_ts_by_key.items()):
    if(e-float(g or.0))>7200.:a._last_telem_ts_by_key.pop(c,None);a._last_telem_sig_by_key.pop(c,None)
   for c in list(a._last_telem_sig_by_key.keys()):
    if c not in a._last_telem_ts_by_key:a._last_telem_sig_by_key.pop(c,None)
  i={"ts":round(e,3),"utc":datetime.fromtimestamp(e,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),**payload}
  try:
   if((a.single_scan or("fetch_json"in a.__dict__))and MARKET_TELEMETRY_FILE==(DATA_DIR/"alpha124_market_telemetry.jsonl")and STATE_FILE==(DATA_DIR/"alpha124_shadow_state.json")and LEDGER_FILE==(DATA_DIR/"alpha124_shadow_ledger.jsonl")):return
   if MARKET_TELEMETRY_FILE!=(DATA_DIR/"alpha124_market_telemetry.jsonl"):b=MARKET_TELEMETRY_FILE
   elif STATE_FILE!=(DATA_DIR/"alpha124_shadow_state.json"):b=STATE_FILE.parent/"alpha124_market_telemetry.jsonl"
   else:b=LEDGER_FILE.parent/"alpha124_market_telemetry.jsonl"
   f=(json.dumps(i,separators=(",",":"))+"\n").encode("utf-8");h=os.open(str(b),os.O_WRONLY|os.O_CREAT|os.O_APPEND,0o664)
   try:
    try:import fcntl;fcntl.flock(h,fcntl.LOCK_EX)
    except Z5:pass
    os.write(h,f)
   finally:
    try:import fcntl;fcntl.flock(h,fcntl.LOCK_UN)
    except Z5:pass
    os.close(h)
  except Z5:pass
 @staticmethod
 def _best_ask_sz(bk):
  b,c=1.,.0
  for a in(bk.get("asks")or[]):
   try:
    p,s=float(a.get("price",0)),float(a.get("size",0))
    if p>0 and s>0 and p<b:b,c=p,s
   except Z5:continue
  return b,c
 def _record_d1_corridor_telemetry(g,pair_type,m_outer,m_inner,dom_info,bk_a,bk_b,now_ts):
  h,i=dom_info["leg_a"],dom_info["leg_b"];b,s=g._best_ask_sz(bk_a);c,t=g._best_ask_sz(bk_b)
  if b>=1. or c>=1.:return
  q,_=extract_best_bid(bk_a.get("bids")or[]);r,_=extract_best_bid(bk_b.get("bids")or[]);u=float(h["fee_rate"])*((b*(1.-b))**float(h.get("fee_exponent",1.)));v=float(i["fee_rate"])*((c*(1.-c))**float(i.get("fee_exponent",1.)));a=[]
  for e,f,j in((q,b,c+v),(r,c,b+u)):
   if e<=.0:continue
   n=.001 if(e>=.96 or e<.04)else.01;m=.001 if(f>.96 or f<=.04)else.01;l=(math.floor((e+n+1e-9)*1e2)/1e2)if(.04+1e-9<round(e+n,4)<.96-1e-9)else round(e+n,3);p=(math.floor((f-m+1e-9)*1e2)/1e2)if(.04+1e-9<round(f-m,4)<.96-1e-9)else round(f-m,3)
   if l<=p+1e-9 and l>e+1e-9:a.append(round(min(l,p)+j,4))
   elif(f-e)>=.01-1e-9 and.15<=f<=.85:a.append(round(e+j,4))
  d=min(a)if a else None;k=g.usd_spot_hist.get(m_outer.asset);o=round(float(k[-1][1]),6)if k else None;g._record_market_telemetry(key=f"D1_{pair_type}_{m_outer.asset}_{m_inner.market_id}",min_interval_sec=10.,now_ts=now_ts,sig=(b,c,d),unchanged_heartbeat_sec=60.,payload={"type":"D1_CORRIDOR","pair_type":pair_type,"asset":m_outer.asset,"regime":dom_info["regime"],"m_outer_id":m_outer.market_id,"m_inner_id":m_inner.market_id,"end_ts":int(m_inner.end_ts),"tte_sec":round(m_inner.end_ts-now_ts,1),"k_low":dom_info["k_low"],"k_high":dom_info["k_high"],"corridor_bps":dom_info["corridor_bps"],"usd_spot":o,"leg_a_ask":b,"leg_b_ask":c,"gross_box_l1":round(b+c,4),"net_box_l1":round(b+u+c+v,4),"maker_anchor_net_l1":d,"l1_min_shares":round(min(s,t),2)})
 def _load_calibration(b):
  if not BACKTEST_CAL_FILE.exists():return
  try:
   d=json.loads(BACKTEST_CAL_FILE.read_text(encoding="utf-8"));c=d.get("option_1_weather",{}).get("calibrated_sigma_c");a=d.get("option_2_barrier_onetouch",{}).get("calibrated_wick_vol_mult")
   if c:b.weather_sigma_c=float(c)
   if a:b.barrier_wick_mult=float(a)
   logger.info(f"Loaded WFO calibration: weather_sigma_c={b.weather_sigma_c}, barrier_wick_mult={b.barrier_wick_mult}")
  except Z5 as e:logger.warning(f"Calibration load notice: {e}")
 @staticmethod
 def _resolve_ledger_path():
  if LEDGER_FILE!=_DEFAULT_LEDGER_FILE:return LEDGER_FILE
  if DATA_DIR!=_DEFAULT_DATA_DIR:return DATA_DIR/"alpha124_shadow_ledger.jsonl"
  if STATE_FILE!=_DEFAULT_STATE_FILE:return STATE_FILE.parent/"alpha124_shadow_ledger.jsonl"
  return LEDGER_FILE
 @staticmethod
 def _is_leaked_unit_test_artifact(rec):
  if STATE_FILE!=_DEFAULT_STATE_FILE:return False
  b=str(rec.get("dedupe_key")or rec.get("position_id")or"")
  if b.startswith("SP4_SUB_st1_st2"):return True
  a=rec.get("extra")or{}
  if str(a.get("market_id")or"")in{"st1","st2"}:return True
  c=a.get("leg_a")or{};d=a.get("leg_b")or{}
  if str(c.get("market_id")or"")in{"st1","st2"}or str(d.get("market_id")or"")in{"st1","st2"}:return True
  return False
 @staticmethod
 def _slim_closed_position_record(p):
  b={"position_id":p.get("position_id"),"dedupe_key":p.get("dedupe_key"),"sleeve":p.get("sleeve"),"asset_or_city":p.get("asset_or_city"),"status":p.get("status"),"entry_ts":p.get("entry_ts"),"closed_ts":p.get("closed_ts"),"entry_eff_px_t1000":p.get("entry_eff_px_t1000"),"won":p.get("won"),"tier_pnls_usd":p.get("tier_pnls_usd")or{}}
  if"legging_adjusted_tier_pnls_usd"in p:b["legging_adjusted_tier_pnls_usd"]=p.get("legging_adjusted_tier_pnls_usd")or{}
  if _is_pre_fix_uma_shock_or_expired_fill(p):b["_uma_pre_fix_shock_or_expired"]=True
  c=p.get("extra")
  if Z0(c,dict):
   a={k:c[k]for k in("event_id","event_dedupe_key")if c.get(k)}
   if a:b["extra"]=a
  return b
 def _hydrate_state(a):
  try:import orjson as _orjson;q=_orjson.loads
  except Z5:q=json.loads
  from src.polymarket_research.riskless_protocol_v2_expansion import(bound_alpha124_closed_positions as e,get_alpha124_sleeve_rollup as u);a._ledger_hydrated_clean=False;a._pre_tail_closed_rollups={"by_sleeve":{},"by_d1_asset":{}}
  if STATE_FILE.exists():
   try:
    st=q(STATE_FILE.read_bytes());a.started_at=st.get("started_at",a.started_at);a.cycle_count=int(st.get("cycle_count",a.cycle_count)or 0);F=st.get("live_bridge_telemetry")
    if Z0(F,dict):
     a._live_bridge_emits_total=int(F.get("emitted_total")or 0);R=F.get("emitted_by_sleeve")
     if Z0(R,dict):a._live_bridge_emits_by_sleeve={str(k):int(v or 0)for k,v in R.items()}
     a._live_bridge_last_emit_ts=float(F.get("last_emit_ts")or.0)
    S=st.get("by_sleeve")
    if Z0(S,dict):a._hydrated_by_sleeve_snapshot={str(k):dict(v)for k,v in S.items()if Z0(v,dict)}
    def i(rec):
     p=rec.get("dedupe_key")
     if p:a.entered_keys.add(str(p))
     k=(rec.get("extra")or{}).get("event_id")
     if k:
      r=rec.get("sleeve")
      if r=="W2_ENSEMBLE_VALUE":a.entered_keys.add(f"W2_EVENT_{k}")
      elif r=="W2_MAKER_OVERROUND":a.entered_keys.add(f"W2M_EVENT_{k}")
    for p in st.get("open_positions",[]):
     if Z0(p,dict)and p.get("position_id")and not a._is_leaked_unit_test_artifact(p):a.open_positions[p["position_id"]]=p;a.entered_keys.add(str(p.get("dedupe_key")or p["position_id"]));i(p)
    for s in st.get("pending_maker_orders",[]):
     if Z0(s,dict)and s.get("order_id")and not a._is_leaked_unit_test_artifact(s):a.pending_maker_orders[s["order_id"]]=s;i(s)
    for p in st.get("recent_closed_positions",[]):
     if Z0(p,dict)and not a._is_leaked_unit_test_artifact(p):a.closed_positions.append(p);i(p)
   except Z5 as Z:logger.warning(f"State hydrate notice: {Z}")
  l=a._resolve_ledger_path();c=set()
  if l.exists():
   try:
    g={str(p.get("position_id"))for p in a.closed_positions if Z0(p,dict)and p.get("position_id")}
    with open(l,"rb")as O:
     for m in O:
      if b"SHADOW_CLOSE"in m:
       try:Q=q(m)
       except Z5:continue
       if Z0(Q,dict)and Q.get("event")=="SHADOW_CLOSE"and Q.get("position_id"):g.add(str(Q["position_id"]))
      elif b"SHADOW_MAKER_CANCEL"in m:
       try:Q=q(m)
       except Z5:continue
       if Z0(Q,dict)and Q.get("event")=="SHADOW_MAKER_CANCEL"and Q.get("order_id"):c.add(str(Q["order_id"]))
    j={};d={};o={str(p.get("position_id"))for p in a.closed_positions if Z0(p,dict)and p.get("position_id")};b=collections.deque(maxlen=4000);f=collections.deque(maxlen=50)
    for P in a.closed_positions:f.append(P)
    with open(l,"rb")as fb:
     for m in fb:
      if not m.strip():continue
      try:r=q(m)
      except Z5:continue
      if not Z0(r,dict)or a._is_leaked_unit_test_artifact(r):continue
      ev=r.get("event")
      if ev in("SHADOW_ENTRY","SHADOW_CLOSE")and r.get("dedupe_key"):b.append(str(r["dedupe_key"]))
      if ev=="SHADOW_ENTRY":
       t=str(r.get("position_id")or"");J=str(r.get("dedupe_key")or"")
       if J and d:
        for X,ad in list(d.items()):
         if str(ad.get("dedupe_key")or"")==J:d.pop(X,None)
       n=(r.get("extra")or{}).get("event_id")
       if n:
        if r.get("sleeve")=="W2_ENSEMBLE_VALUE":b.append(f"W2_EVENT_{n}")
        elif r.get("sleeve")=="W2_MAKER_OVERROUND":b.append(f"W2M_EVENT_{n}")
       if t and t not in g:j[t]={k:v for k,v in r.items()if k!="event"}
      elif ev=="SHADOW_CLOSE":
       t=str(r.get("position_id")or"")
       if t:
        j.pop(t,None);a.open_positions.pop(t,None)
        if t not in o:
         o.add(t);A={k:v for k,v in r.items()if k!="event"};G=a._slim_closed_position_record(A);f.append(A);a.closed_positions.append(G)
         if len(a.closed_positions)>=3500:e(a,STRATEGY_EPOCH_MIN_TS,_is_pre_fix_uma_shock_or_expired_fill,max_keep=2500)
      elif ev=="SHADOW_MAKER_POST":
       z=str(r.get("order_id")or"")
       if z and z not in c:
        d[z]={k:v for k,v in r.items()if k!="event"}
        if r.get("dedupe_key"):b.append(str(r["dedupe_key"]))
        n=(r.get("extra")or{}).get("event_id")
        if n and r.get("sleeve")=="W2_MAKER_OVERROUND":b.append(f"W2M_EVENT_{n}")
      elif ev=="SHADOW_MAKER_CANCEL":
       z=str(r.get("order_id")or"")
       if z:
        y=d.pop(z,None);a.pending_maker_orders.pop(z,None)
        if y and y.get("dedupe_key"):a.entered_keys.discard(str(y["dedupe_key"]))
        n=((y or r).get("extra")or{}).get("event_id")
        if n and(y or r).get("sleeve")=="W2_MAKER_OVERROUND":a.entered_keys.discard(f"W2M_EVENT_{n}")
     if Z2(os,"posix_fadvise")and Z2(os,"POSIX_FADV_DONTNEED"):
      try:os.posix_fadvise(fb.fileno(),0,0,os.POSIX_FADV_DONTNEED)
      except OSError:pass
    a.entered_keys.update(b);h={}
    for B in f:
     B.pop("_slim_shadow_ref",None);M=str(B.get("position_id")or"")
     if M:h[M]=B
    if h:
     for W,Y in enumerate(a.closed_positions):
      I=str(Y.get("position_id")or"")
      if I in h:a.closed_positions[W]=h[I]
    for t,H in j.items():
     if t not in a.open_positions and t not in o:a.open_positions[t]=H
    for z,K in d.items():
     if z not in a.pending_maker_orders or float(K.get("last_repeg_ts")or.0)>float(a.pending_maker_orders[z].get("last_repeg_ts")or.0):a.pending_maker_orders[z]=K
    a._ledger_hydrated_clean=True
   except Z5 as Z:logger.warning(f"Ledger hydrate notice: {Z}")
  e(a,STRATEGY_EPOCH_MIN_TS,_is_pre_fix_uma_shock_or_expired_fill,max_keep=2500);w=a.__dict__.setdefault("_grad8_promoted_logged",set())
  for x,D in(Z1(a,"_hydrated_by_sleeve_snapshot",None)or{}).items():
   if Z0(D,dict)and bool(D.get("grad8_live_promoted"))and not is_shadow_sleeve_quarantined(x):
    T=_filter_epoch_closed_positions(x,[p for p in a.closed_positions if p.get("sleeve")==x]);_,U,V,*_=u(a,x)
    if(U-V)==0 and not any(not p.get("won")for p in T):w.add(x)
  for L,ab in list(a.pending_maker_orders.items()):
   if is_shadow_sleeve_quarantined(str(ab.get("sleeve")or"")):
    a.pending_maker_orders.pop(L,None)
    if L not in c:a._append_ledger({"event":"SHADOW_MAKER_CANCEL","reason":"SLEEVE_QUARANTINED",**ab})
  if is_shadow_sleeve_quarantined("P1_PREOPEN_MAKER_STRADDLE"):a.pending_preopen_straddles.clear()
  for C,E in list(a.pending_zero_fee_maker_anchors.items()):
   if not Z0(E,dict):a.pending_zero_fee_maker_anchors.pop(C,None);continue
   N=str(E.get("sleeve")or"ZF_INTRADAY_MAKER_BOX")
   if is_shadow_sleeve_quarantined(N):a.pending_zero_fee_maker_anchors.pop(C,None)
  import gc as _gc;_gc.collect();a._release_unused_heap_memory()
 def _append_ledger(self,rec):
  a=self._resolve_ledger_path();a.parent.mkdir(parents=True,exist_ok=True)
  with open(a,"a",encoding="utf-8")as f:f.write(json.dumps(rec)+"\n")
 async def get_session(a):
  if a.session is None or a.session.closed:a.session=aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=24,enable_cleanup_closed=True),headers={"User-Agent":"DominusAlpha124Shadow/1.0","Accept":"application/json"},max_line_size=65536,max_field_size=65536)
  return a.session
 def _on_chainlink_ws_tick(a,asset,ts_sec,price_usd):
  if price_usd<=.0 or not math.isfinite(price_usd):return
  a.spots[asset]=price_usd;a.usd_direct_flags[asset]=True;b=a.usd_spot_hist.get(asset)
  if b is None:b=collections.deque(maxlen=450);a.usd_spot_hist[asset]=b
  if b and abs(ts_sec-float(b[-1][0]))<.05:b[-1]=(ts_sec,price_usd)
  elif b and ts_sec<float(b[-1][0]):return
  else:b.append((ts_sec,price_usd))
 async def _fetch_series(a,slug,limit=5,timeout=5.,end_date_min=""):
  q=f"&end_date_min={end_date_min}&order=endDate&ascending=true"if end_date_min else"";b=await a.fetch_json(f"{GAMMA_URL}/events?series_slug={slug}&closed=false{q}&limit={limit}",timeout=timeout)
  if Z0(b,list):
   for c in b:a._strip_gamma_bloat_inplace(c)
  elif Z0(b,dict):a._strip_gamma_bloat_inplace(b)
  return b
 async def fetch_json(b,url,timeout=5.):
  d=(not b.single_scan)and("/book?token_id="in str(url));a=""
  if d:
   a=str(url).split("token_id=",1)[1].split("&",1)[0].strip();f=time.time()
   if b._ws_books:
    h=b._ws_books.get(a)
    if h is not None and((f-h[0])<=1.5 or b._is_ws_book_live_on_healthy_shard(a,h[0],f,max_shard_silence_sec=5.)):
     l=h[1]
     if l.get("asks")or l.get("bids"):return l
   e=Z1(b,"_ws_subscribed_tokens",None)or set();p=12. if a in e else 45.;j=(b.__dict__.get("_rest_books_cache")or{}).get(a)
   if j is not None and(f-float(j[0]))<=p:
    k=j[1]
    if Z0(k,dict)and(k.get("asks")or k.get("bids")):return k
   m=(b.__dict__.get("_rest_empty_books_ts")or{}).get(a)
   if m is not None and(f-float(m))<=(20. if a in e else 90.):return None
  q=await b.get_session()
  if d:
   g=b.__dict__.get("_book_get_sem")
   if g is None:g=asyncio.Semaphore(4);b.__dict__["_book_get_sem"]=g
   async with g:
    try:
     async with q.get(url,timeout=aiohttp.ClientTimeout(total=timeout))as i:
      if i.status==200:
       c=await i.json()
       if Z0(c,dict):
        c=b._slim_rest_book(c)
        if a:
         n=b.__dict__.setdefault("_rest_books_cache",{});n[a]=(time.time(),c);b.__dict__.setdefault("_rest_empty_books_ts",{}).pop(a,None)
         if len(n)>384:
          for o,_ in sorted(n.items(),key=lambda r:float(r[1][0]))[:-320]:n.pop(o,None)
       return c
      if i.status==404 and a:b.__dict__.setdefault("_rest_empty_books_ts",{})[a]=time.time()
    except Z5:return None
    return None
  try:
   async with q.get(url,timeout=aiohttp.ClientTimeout(total=timeout))as i:
    if i.status==200:return await i.json()
  except Z5:return None
  return None
 async def fetch_book_after_latency(self,token_id,latency_ms=50):
  if latency_ms>0:await asyncio.sleep(latency_ms/1e3)
  return await self.fetch_json(f"{CLOB_URL}/book?token_id={token_id}",timeout=3.5)
 def _rebuild_ws_book_dict(self,asset_id,bids_map,asks_map,now_ts):b=[{"price":f"{px:.4f}","size":f"{sz:.4f}"}for px,sz in sorted(bids_map.items(),key=lambda kv:-kv[0])[:20]if px>.0 and sz>.0];a=[{"price":f"{px:.4f}","size":f"{sz:.4f}"}for px,sz in sorted(asks_map.items(),key=lambda kv:kv[0])[:20]if px>.0 and sz>.0];self._ws_books[asset_id]=(now_ts,{"asset_id":asset_id,"bids":b,"asks":a})
 def _apply_ws_book_snapshot(c,asset_id,bids_raw,asks_raw,now_ts,from_rest=False):
  if not asset_id:return
  b={};a={}
  for e in bids_raw or():
   try:
    f=round(float(e.get("price",.0)),4);g=float(e.get("size",.0))
    if f>.0 and g>.0:b[f]=g
   except Z5:continue
  for e in asks_raw or():
   try:
    f=round(float(e.get("price",.0)),4);g=float(e.get("size",.0))
    if f>.0 and g>.0:a[f]=g
   except Z5:continue
  c._ws_raw_levels[asset_id]=(b,a);c._rebuild_ws_book_dict(asset_id,b,a,now_ts)
  if from_rest:c._ws_rest_seeded.add(asset_id)
  else:
   c._ws_rest_seeded.discard(asset_id);c.__dict__.setdefault("_ws_last_reconciled_ts",{})[asset_id]=now_ts
   if _STAGE_B_DECAY_TRACKER is not None and not c.single_scan:d=min(a.keys())if a else.0;_STAGE_B_DECAY_TRACKER.on_top_of_book_tick(asset_id,d,a.get(d,.0)if d>.0 else.0)
 def _drop_ws_book(a,asset_id):a._ws_books.pop(asset_id,None);a._ws_raw_levels.pop(asset_id,None);a._ws_rest_seeded.discard(asset_id);a.__dict__.get("_ws_last_reconciled_ts",{}).pop(asset_id,None)
 def _apply_ws_price_changes(k,asset_id,changes,now_ts):
  l=k._ws_raw_levels.get(asset_id)
  if l is None:return False
  b,a=l;h=False
  for m in changes or():
   try:
    o=round(float(m.get("price",.0)),4);p=float(m.get("size",.0));n=str(m.get("side")or"").upper()
    if o<=.0:continue
    f=b if n=="BUY"else a
    if p<=.0:
     if o in f:f.pop(o,None);h=True
    else:f[o]=p;h=True
   except Z5:continue
  i=max(b.keys())if b else.0;c=min(a.keys())if a else.0;g=bool(b and a and i>=c)
  if not g:
   e=None;d=None
   for m in changes or():
    try:
     if m.get("best_bid")not in(None,""):e=float(m.get("best_bid"))
     if m.get("best_ask")not in(None,""):d=float(m.get("best_ask"))
    except Z5:continue
   if e is not None and.0<e<1. and abs(e-i)>1e-6:g=True
   if d is not None and.0<d<1. and abs(d-c)>1e-6:g=True
  if g:k._drop_ws_book(asset_id);return False
  if h:
   if len(b)>80:
    for j in sorted(b.keys(),reverse=True)[50:]:b.pop(j,None)
   if len(a)>80:
    for j in sorted(a.keys())[50:]:a.pop(j,None)
   k.__dict__.setdefault("_ws_last_reconciled_ts",{})[asset_id]=now_ts
   if Z0(k._ws_books,_LazyWsBooksDict):k._ws_books.mark_dirty(asset_id,now_ts)
   else:k._rebuild_ws_book_dict(asset_id,b,a,now_ts)
   if _STAGE_B_DECAY_TRACKER is not None and not k.single_scan:_STAGE_B_DECAY_TRACKER.on_top_of_book_tick(asset_id,c,a.get(c,.0)if c>.0 else.0)
  return h
 def _load_dormant_priority_ws_tokens(d,now_ts,max_bps=75.,max_tokens=1200):
  b=d.__dict__.get("_dormant_opps_path")
  if b is not None:c=Path(b)
  elif d.single_scan or("fetch_json"in d.__dict__):return[]
  else:c=PROJECT_ROOT/"data"/"full_throttle"/"pipeline"/"dormant_opportunities.json"
  a=d.__dict__.get("_dormant_ws_cache")
  if Z0(a,tuple)and len(a)==3 and(now_ts-float(a[0]))<10.:return list(a[2][:max_tokens])
  try:
   if not c.is_file():d.__dict__["_dormant_ws_cache"]=(now_ts,0,[]);return[]
   n=int(c.stat().st_mtime_ns)
   if Z0(a,tuple)and len(a)==3 and int(a[1])==n:d.__dict__["_dormant_ws_cache"]=(now_ts,n,a[2]);return list(a[2][:max_tokens])
   l=c.read_bytes();p=_orjson.loads(l)if _orjson is not None else json.loads(l.decode("utf-8"));i=p.get("entries")if Z0(p,dict)else(p if Z0(p,list)else[]);m=[]
   for g in(i or()):
    if not Z0(g,dict):continue
    o={str(x).strip()for x in(g.get("market_ids")or())if x}
    if o&{"6707502","6707503"}:continue
    k=g.get("gap_to_breakeven_bps",g.get("distance_to_breakeven_bps",g.get("best_gap_to_breakeven_bps",9999.)));j=float(k if k is not None else 9999.)
    if j<=float(max_bps):
     q=0 if str(g.get("family_code")or"A").strip().upper()!="A"else 1;e=[str(t).strip()for t in(g.get("instrument_ids")or g.get("token_ids")or())if str(t or"").strip()]
     if e:m.append((q,j,e))
   m.sort(key=lambda r:(r[0],r[1]));f=[];h=set()
   for _,_,e in m:
    for s in e:
     if s not in h:
      h.add(s);f.append(s)
      if len(f)>=1400:break
    if len(f)>=1400:break
   d.__dict__["_dormant_ws_cache"]=(now_ts,n,f);return f[:max_tokens]
  except Z5:return[]
 def _desired_d1_ws_tokens(c,now_ts,max_cap=1250):
  B=[];D=set();j=set()
  def a(tok,*,is_nr=False):
   if len(B)>=max_cap:return False
   b=str(tok or"").strip()
   if b and b not in D:
    D.add(b);B.append(b)
    if is_nr:j.add(b)
   elif b and is_nr:j.add(b)
   return len(B)<max_cap
  for q,i in list(c.dominance_pairs.values())+list(c.dominance_4h_pairs.values()):
   if float(i.end_ts)<=now_ts+5.:continue
   for tok in(q.up_token,q.down_token,i.up_token,i.down_token):a(tok)
  if not is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK"):
   for p in list(c.twap_candles.values()):
    if float(p.end_ts)>now_ts+5.:a(p.up_token);a(p.down_token)
  c._ws_d1_priority_tokens=set(B)
  for x in list(c.pyth_daily_markets.values())+list(c.daily_updown_markets.values()):
   if float(x.end_ts)>now_ts+60.:a(x.up_token);a(x.down_token)
  for l in list(c.strike_ladders.values()):
   if not l or float(l[0].end_ts)<=now_ts+60.:continue
   t=float(c.spots.get(l[0].asset)or.0);v=sorted(l,key=lambda r:abs(float(r.strike)-t))if t>.0 else list(l)
   for r in v[:4]:a(r.yes_token);a(r.no_token)
  for A in list(c.negrisk_ladders.values()):
   if not A or float(A[0].end_ts)<=now_ts+60.:continue
   h=float(c.spots.get(A[0].asset)or.0);u=sorted(A,key=lambda b:abs(.5*(float(b.k_low or h)+float(b.k_high or h))-h))if h>.0 else list(A)
   for b in u[:4]:a(b.yes_token);a(b.no_token)
  def d(br,attr):return br.get(attr)if Z0(br,dict)else Z1(br,attr,None)
  for o in sorted(list(c.negrisk_zero_slates.values()),key=lambda s:float(s.end_ts)):
   if float(o.end_ts)<=now_ts+60. or len(o.brackets)>15:continue
   for I in o.brackets:a(d(I,"no_token"),is_nr=True);a(d(I,"yes_token"),is_nr=True)
  for g in sorted(list(c.negrisk_convert_slates.values()),key=lambda s:(not bool(s.is_closed_convert_safe),float(s.end_ts))):
   if float(g.end_ts)<=now_ts+60. or len(g.brackets)>15:continue
   for G in g.brackets:
    a(d(G,"no_token"),is_nr=True)
    if g.is_closed_convert_safe:a(d(G,"yes_token"),is_nr=True)
  for m in sorted(list(c.counting_slates.values()),key=lambda s:float(Z1(s,"window_end_ts",None)or Z1(s,"end_ts",.0)or.0)):
   if float(Z1(m,"window_end_ts",None)or Z1(m,"end_ts",.0)or.0)<=now_ts+60. or len(m.brackets)>15:continue
   for H in m.brackets:a(d(H,"no_token"),is_nr=True);a(d(H,"yes_token"),is_nr=True)
  for e in list(c.uma_proposed_markets.values())[:150]:
   if Z0(e,dict):
    k=_parse_clob_tokens(e)
    if k:a(k[0],is_nr=True);a(k[1],is_nr=True)
    else:a(e.get("win_token")or e.get("yes_token"),is_nr=True);a(e.get("lose_token")or e.get("no_token"),is_nr=True)
  for z in sorted((c.__dict__.get("_ws_reactive_bin_metas")or()),key=lambda J:(0 if float(J.get("fee_rate")or.0)<=1e-9 else 1,float(J.get("end_ts")or(now_ts+86400.))))[:160]:
   if float(z.get("end_ts")or(now_ts+86400.))>now_ts+60.:a(z.get("yes_token_id"),is_nr=True);a(z.get("no_token_id"),is_nr=True)
  f=c._load_dormant_priority_ws_tokens(now_ts,max_bps=75.,max_tokens=max_cap)
  for F in f[:650]:a(F,is_nr=True)
  for w in list(c.multi_sport_games.values())+list(c.nba_games.values()):
   E=float(Z1(w,"end_ts",.0)or.0)
   if 60.<(E-now_ts)<=21600.:
    for C in("ml_a_token","ml_b_token"):a(Z1(w,C,None))
    for y in(Z1(w,"spreads",None)or())[:3]:
     if Z0(y,dict):a(y.get("yes_token"));a(y.get("no_token"))
  for n in f[650:]:
   if not a(n,is_nr=True):break
  c._ws_nr_priority_tokens=j;return B
 def _partition_ws_shards(self,now_ts,max_shards=6,per_shard=250):a=self._desired_d1_ws_tokens(now_ts,max_cap=max_shards*per_shard);return[a[i*per_shard:(i+1)*per_shard]for i in range(max_shards)]
 def _sync_ws_subscribed_union(b):
  a=set()
  for c in b._ws_shard_tokens.values():a.update(c)
  b._ws_subscribed_tokens=a
 async def _run_single_clob_ws_shard(a,shard_idx):
  b=a.__dict__.setdefault("_ws_shard_last_rx_ts",{})
  while not a.single_scan:
   r=a._partition_ws_shards(time.time());o=r[shard_idx]if shard_idx<len(r)else[]
   if not o:
    b.pop(shard_idx,None)
    for y in list(a._ws_shard_tokens.pop(shard_idx,set())):a._drop_ws_book(y)
    a._sync_ws_subscribed_union();await asyncio.sleep(1.5);continue
   try:
    G=await a.get_session()
    async with G.ws_connect(CLOB_WS_URL,heartbeat=15.,max_msg_size=4*1024*1024,timeout=aiohttp.ClientWSTimeout(ws_close=5.))as I:
     v=a._ws_shard_tokens.get(shard_idx,set())
     for y in list(v|set(o)):a._drop_ws_book(y)
     c=set(o);a._ws_shard_tokens[shard_idx]=c;a._sync_ws_subscribed_union();await I.send_str(json.dumps({"assets_ids":o,"type":"market"}));j=time.time();f=j;b[shard_idx]=f
     while not a.single_scan:
      u=time.time()
      if(u-j)>=2.:
       j=u;s=a._partition_ws_shards(u);d=set(s[shard_idx]if shard_idx<len(s)else[]);p=set()
       for D,z in a._ws_shard_tokens.items():
        if D!=shard_idx:p.update(z)
       d-=p
       for q in list(c-d):
        c.discard(q)
        if q not in p:a._drop_ws_book(q)
       a._sync_ws_subscribed_union()
       if not d:break
       x=sorted(d-c)
       if x:await I.send_str(json.dumps({"assets_ids":x,"operation":"subscribe"}));c.update(x);a._sync_ws_subscribed_union()
       elif len(c)>len(d)+32:break
      if(u-f)>30.:break
      try:E=await asyncio.wait_for(I.receive(),timeout=2.)
      except asyncio.TimeoutError:continue
      if E.type in(aiohttp.WSMsgType.CLOSED,aiohttp.WSMsgType.CLOSING,aiohttp.WSMsgType.ERROR):break
      if E.type not in(aiohttp.WSMsgType.TEXT,aiohttp.WSMsgType.BINARY):continue
      g=E.data
      if not g or g in("PONG",b"PONG"):f=time.time();b[shard_idx]=f;continue
      e=time.time();f=e;b[shard_idx]=e;n=_orjson.loads(g)if _orjson is not None else json.loads(g);l=False;m=False;i=a._ws_d1_priority_tokens;k=a._ws_nr_priority_tokens
      if Z0(n,list):
       for t in n:
        if Z0(t,dict):
         h=str(t.get("asset_id")or"")
         if h in c:
          C=t.get("tick_size")or t.get("minimum_tick_size")
          if C:a.__dict__.setdefault("_token_tick_sizes",{})[h]=str(C)
          a._apply_ws_book_snapshot(h,t.get("bids")or[],t.get("asks")or[],e);l=l or(h in i);m=m or(h in k)
      elif Z0(n,dict):
       A=n.get("event_type")
       if A=="book":
        h=str(n.get("asset_id")or"")
        if h in c:
         B=n.get("tick_size")or n.get("minimum_tick_size")
         if B:a.__dict__.setdefault("_token_tick_sizes",{})[h]=str(B)
         a._apply_ws_book_snapshot(h,n.get("bids")or[],n.get("asks")or[],e);l=l or(h in i);m=m or(h in k)
       elif A=="tick_size_change":
        h=str(n.get("asset_id")or"");F=n.get("new_tick_size")or n.get("tick_size")
        if h and F:
         a.__dict__.setdefault("_token_tick_sizes",{})[h]=str(F)
         if h in a._ws_books and Z0(a._ws_books[h][1],dict):a._ws_books[h][1]["minimum_tick_size"]=str(F)
       elif A=="price_change":
        w={}
        for J in n.get("price_changes")or():
         h=str(J.get("asset_id")or"")
         if h in c:w.setdefault(h,[]).append(J)
        for h,H in w.items():
         if a._apply_ws_price_changes(h,H,e):
          if h in i:l=True
          if h in k:m=True
      if(l and(a.is_in_same_oracle_overlap_window(e)or bool(a.pending_maker_anchors))and(e-Z1(a,"_last_ws_d1_wake_ts",.0))>=.12):a._last_ws_d1_wake_ts=e;a._ws_d1_wakeup.set()
      if m and(e-Z1(a,"_last_ws_nr_wake_ts",.0))>=.12:a._last_ws_nr_wake_ts=e;a._ws_nr_wakeup.set();a._ws_d1_wakeup.set()
   except asyncio.CancelledError:b.pop(shard_idx,None);raise
   except Z5:b.pop(shard_idx,None);await asyncio.sleep(1.)
   finally:b.pop(shard_idx,None)
 async def _scan_ws_reactive_negrisk_arbs(d,now_ts):
  from src.polymarket_research.riskless_machine_gun_engine import detect_nr3_synthetic_all_yes_overround as i;from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as q;y=[];C=q.snapshot.get("riskless_boxes",{});z=d.__dict__.get("_ws_dead_q_by_event")or{}
  for A,a in enumerate(list(d.negrisk_convert_slates.values())):
   if(A&15)==15:await asyncio.sleep(0)
   if a.end_ts<=now_ts+65. or len(a.brackets)>15:continue
   if(a.end_ts-now_ts)<=172800. and len(a.brackets)>=2:
    h={};k={}
    for af in a.brackets:
     E=str(af.get("no_token")or"");S=d._get_fresh_ws_book(E,now_ts,max_age_sec=15.)if E else None
     if S is not None:
      U,Z=d._best_ask_sz(S)
      if U<1. and Z>=5. and(U*Z)>=1.:h[E]=U;k[E]=S
    if len(h)>=2:
     for B in detect_negrisk_no_pair_boxes(a,h,max_box_cost_net=.992):
      f,g=B["bracket_a"],B["bracket_b"];H=max(float(f.get("fee_rate")or.0),float(g.get("fee_rate")or.0));N=.992 if H==.0 else.988
      if float(B["box_cost_net"])>N:continue
      L=k.get(str(f["no_token"]));M=k.get(str(g["no_token"]))
      if not L or not M:continue
      d.emit_live_two_leg_box_candidate(sleeve_source="XV_SUBSET_NO_2LEG_BOX",box_type="NEGRISK_2LEG",asset="NEGRISK",dedupe_key=f"NRCONV_2L_{a.event_id}_{f['market_id']}_{g['market_id']}",leg_a={"token_id":f["no_token"],"opp_token_id":f["yes_token"],"condition_id":f["condition_id"],"side":"NO","label":f"NO[{f['label']}]","market_id":f["market_id"],"fee_rate":float(f.get("fee_rate")or.0),"fee_exponent":float(f.get("fee_exponent")or 1.),"neg_risk":True,"strike":1e2},leg_b={"token_id":g["no_token"],"opp_token_id":g["yes_token"],"condition_id":g["condition_id"],"side":"NO","label":f"NO[{g['label']}]","market_id":g["market_id"],"fee_rate":float(g.get("fee_rate")or.0),"fee_exponent":float(g.get("fee_exponent")or 1.),"neg_risk":True,"strike":1e2},bk_a=L,bk_b=M,close_ts=float(a.end_ts),now_ts=now_ts,max_box_cost_override=N,extra_fields={"sub_sleeve":"NR2_MUTUALLY_EXCLUSIVE_NO_PAIRS","neg_risk_augmented":bool(Z1(a,"neg_risk_augmented",False)),"event_id":str(a.event_id)})
   if not a.is_closed_convert_safe:continue
   e={};n=True
   for ah in a.brackets:
    for ag in(ah.get("no_token"),ah.get("yes_token")):
     v=str(ag or"");p=d._ws_books.get(v)if v else None
     if(p is None or v in d._ws_rest_seeded or((now_ts-float(p[0]))>2.5 and not d._is_ws_book_live_on_healthy_shard(v,float(p[0]),now_ts,max_shard_silence_sec=5.))):n=False;break
     e[v]=p[1]
    if not n:break
   if not n:continue
   t=detect_negrisk_convert_positions_arbs(a,e,target_budget_usd=BANKROLL_TICKETS["T1000"]["NR_CONV_NO_BASKET_ARB"],min_net_edge_per_share=.005,min_shares=8)
   if t:await d.execute_negrisk_convert_positions_arb(a,t[0],e,y)
   m=(all(float(b.get("fee_rate",.0)or.0)<=1e-9 for b in a.brackets)and(a.end_ts-now_ts)<=172800.);w=detect_nr2_convert_no_subset_arbs(a,e,target_budget_usd=BANKROLL_TICKETS["T1000"]["NR2_CONVERT_NO_SUBSET_ARB"],min_edge_pure_cash=.006 if m else.012,min_edge_with_yes_sell=.0085 if m else.015,min_shares=5 if m else 6)
   if w:await d.execute_nr2_subset_convert_arb(a,w[0],e,y)
   F=i(a,e,target_budget_usd=30.,min_net_edge_per_set=.008,min_shares=5)
   if F is not None:d.emit_live_negrisk_convert_candidate(sleeve_source="NR2_CONVERT_NO_SUBSET_ARB",spec=a,dedupe_key=f"NR3_OVR_{a.event_id}",arb_hit=F,books_by_token=e,now_ts=now_ts)
   O=z.get(a.event_id)
   if O and bool(C.get("enable_nr_m1_dead_seed_fanout",True)):
    K=detect_nr_m1_dead_seed_fanout(a,O,e,fee_bips=int(Z1(a,"fee_bips",0)or 0),min_shares=5.,min_net_edge_usd=.0035)
    if K is not None:d.emit_live_negrisk_convert_candidate(sleeve_source="W_PRUNE1_DEAD_NO_BOND",spec=a,dedupe_key=f"NRM1_WS_{a.event_id}_Q{K['dead_question_index']}",arb_hit=K,books_by_token=e,now_ts=now_ts,fee_bips=int(Z1(a,"fee_bips",0)or 0))
  s=d.__dict__.get("_ws_reactive_bin_metas")or d.zerofee_general_binaries[:200]
  if s and bool(C.get("enable_zerofee1_mergeable_sweeper",True)):
   o=max(.001,float(C.get("zerofee1_min_net_edge_bps",15.)or 15.)/1e4);r=round(1.-o,4);l=[]
   for R,Q in enumerate(s):
    if(R&31)==31:await asyncio.sleep(0)
    if float(Q.get("end_ts")or(now_ts+86400.))<=now_ts+65.:continue
    J=str(Q.get("yes_token_id")or Q.get("yes_token")or"");I=str(Q.get("no_token_id")or Q.get("no_token")or"")
    if not J or not I:continue
    X=d._get_fresh_ws_book(J,now_ts,max_age_sec=15.);W=d._get_fresh_ws_book(I,now_ts,max_age_sec=15.)
    if X and W:V,ae=extract_best_bid(X.get("bids")or[]);T,ac=extract_best_bid(W.get("bids")or[]);aa,ad=d._best_ask_sz(X);Y,ab=d._best_ask_sz(W);l.append({**Q,"yes_token_id":J,"no_token_id":I,"yes_bid":V,"yes_bid_size":(ae/V)if V>0 else.0,"no_bid":T,"no_bid_size":(ac/T)if T>0 else.0,"yes_ask":aa if aa<1. else.0,"yes_ask_size":ad,"no_ask":Y if Y<1. else.0,"no_ask_size":ab,"bk_yes":X,"bk_no":W})
   if l:
    G={x["condition_id"]:x for x in l}
    for u in scan_full_universe_c1_and_ctf_overround(l,min_underround_edge=o,min_overround_edge=.0045):
     c=G.get(str(u.get("condition_id")or""))
     if not c:continue
     if u.get("sleeve")=="C1_BINARY_COMPLETE_SET"and float(u["cost_per_share"])<=r+1e-6:D=float(c.get("fee_rate")or.0);P=("ZEROFEE1_C1_COMPLETE_SET"if(D<=1e-9 and not bool(c.get("neg_risk")))else"C1_BINARY_COMPLETE_SET");d.emit_live_two_leg_box_candidate(box_type="COMPLETE_SET",sleeve_source=P,asset=c["asset"],dedupe_key=f"C1V2_{c['market_id']}",leg_a={"token_id":c["yes_token_id"],"opp_token_id":c["no_token_id"],"label":"YES","side":"YES","market_id":c["market_id"],"condition_id":c["condition_id"],"fee_rate":D,"fee_exponent":c["fee_exponent"],"neg_risk":c["neg_risk"],"end_ts":c["end_ts"]},leg_b={"token_id":c["no_token_id"],"opp_token_id":c["yes_token_id"],"label":"NO","side":"NO","market_id":c["market_id"],"condition_id":c["condition_id"],"fee_rate":D,"fee_exponent":c["fee_exponent"],"neg_risk":c["neg_risk"],"end_ts":c["end_ts"]},bk_a=c["bk_yes"],bk_b=c["bk_no"],close_ts=c["end_ts"],now_ts=now_ts,max_box_cost_override=r,extra_fields={"sub_sleeve":"ZEROFEE1_C1_COMPLETE_SET"if D<=1e-9 else"C1_BINARY_COMPLETE_SET","volume_24hr":float(c.get("volume_24hr")or.0)})
     elif u.get("sleeve")=="CTF_OVERROUND_MINT_SELL"and not c["neg_risk"]:from src.polymarket_research.riskless_protocol_v2_expansion import emit_c1_split_sell_overround_from_scan as j;j(d,c,u,now_ts)
 async def _run_clob_d1_ws_loop(a):
  if a.single_scan:return
  await asyncio.gather(*(a._run_single_clob_ws_shard(b)for b in range(6)))
 def _is_ws_book_live_on_healthy_shard(e,token_id,book_ts,now_ts,max_shard_silence_sec=5.,max_quiet_book_age_sec=120.):
  if not token_id or Z1(e,"single_scan",False):return False
  if token_id in Z1(e,"_ws_rest_seeded",set()):return False
  a=e.__dict__.get("_ws_shard_tokens");c=e.__dict__.get("_ws_shard_last_rx_ts")
  if not a or not c:return False
  b=float((e.__dict__.get("_ws_last_reconciled_ts")or{}).get(token_id,.0)or.0);d=max(float(book_ts),b)
  if(float(now_ts)-d)>float(max_quiet_book_age_sec):return False
  for h,f in a.items():
   if token_id in f:
    g=float(c.get(h,.0)or.0)
    if g>.0 and(float(now_ts)-g)<=float(max_shard_silence_sec):return True
  return False
 def _get_fresh_ws_book(d,token_id,now_ts,max_age_sec=5.):
  c=str(token_id or"")
  if not c or c in Z1(d,"_ws_rest_seeded",set()):return None
  a=d._ws_books.get(c)if Z1(d,"_ws_books",None)is not None else None
  if a is None:return None
  if(float(now_ts)-float(a[0]))>float(max_age_sec)and not d._is_ws_book_live_on_healthy_shard(c,float(a[0]),float(now_ts),max_shard_silence_sec=min(float(max_age_sec),5.)):return None
  f=a[1]
  if Z0(f,dict):
   e=(d.__dict__.get("_token_tick_sizes")or{}).get(c);g=max((float(b.get("price",0)or 0)for b in(f.get("bids")or[])if Z0(b,dict)),default=.0)
   if g>=.96 and str(e or f.get("minimum_tick_size")or"")=="0.01":f.pop("minimum_tick_size",None)
   elif e:f["minimum_tick_size"]=e
  return f if Z0(f,dict)and(f.get("asks")or f.get("bids"))else None
 async def fetch_books_batch(c,token_ids,timeout=3.):
  D=list(dict.fromkeys(str(t)for t in token_ids if t))
  if not D:return{}
  if"fetch_json"in c.__dict__:F=await asyncio.gather(*(c.fetch_json(f"{CLOB_URL}/book?token_id={t}",timeout=timeout)for t in D));return{t:M for t,M in zip(D,F)if Z0(M,dict)}
  H={};q=[];v=time.time();A=not c.single_scan;f=c.__dict__.setdefault("_token_tick_sizes",{});s=c.__dict__.setdefault("_token_tick_boundary_ts",{});d=c.__dict__.setdefault("_rest_books_cache",{});e=c.__dict__.setdefault("_rest_empty_books_ts",{});g=c.__dict__.setdefault("_ws_last_reconciled_ts",{})
  for t in D:
   a=c._ws_books.get(t)if A else None;u=(max((float(b.get("price",0)or 0)for b in(a[1].get("bids")or[])if Z0(b,dict)),default=.0)if a is not None and Z0(a[1],dict)else.0)
   if a is not None and Z0(a[1],dict)and u>=.96 and str(a[1].get("minimum_tick_size")or"")=="0.01":a[1].pop("minimum_tick_size",None)
   l=(u>=.96 and str(f.get(t)or"")in("","0.01")and(v-float(s.get(t,.0)))>=8.);G=a is not None and((v-a[0])<=1.5 or c._is_ws_book_live_on_healthy_shard(t,a[0],v,max_shard_silence_sec=5.))
   if(G and(a[1].get("bids")or a[1].get("asks"))and not l):
    if t in f and not(u>=.96 and str(f.get(t)or"")=="0.01"):a[1]["minimum_tick_size"]=f[t]
    H[t]=a[1];continue
   if A:
    z=t in c._ws_subscribed_tokens;J=12. if z else 45.;k=d.get(t)
    if k is not None and(v-float(k[0]))<=J and Z0(k[1],dict):
     E=max((float(b.get("price",0)or 0)for b in(k[1].get("bids")or[])if Z0(b,dict)),default=.0);p=(E>=.96 and str(f.get(t)or"")in("","0.01")and(v-float(s.get(t,.0)))>=8.)
     if not p:H[t]=k[1];continue
    I=e.get(t)
    if I is not None and(v-float(I))<=(20. if z else 90.):continue
   q.append(t)
  if not q:return H
  L=await c.get_session();B=c.__dict__.get("_books_post_sem")
  if B is None:B=asyncio.Semaphore(4);c.__dict__["_books_post_sem"]=B
  def n(t_id,bk,ts_now):
   if not Z0(bk,dict):return
   i=bk.get("minimum_tick_size")or bk.get("tick_size")
   if i:f[t_id]=str(i);s[t_id]=ts_now;bk["minimum_tick_size"]=str(i)
   b=c._slim_rest_book(bk);H[t_id]=b;d[t_id]=(ts_now,b);e.pop(t_id,None);g[t_id]=ts_now
  async def h(sub_chunk):
   async with B:
    N=0
    try:
     R=[{"token_id":t}for t in sub_chunk];S=max(float(timeout),6.5)if len(sub_chunk)>100 else float(timeout);O={"timeout":aiohttp.ClientTimeout(total=S+2.5,sock_read=S)if aiohttp is not None else S}
     if _orjson is not None:O["data"]=_orjson.dumps(R);O["headers"]={"Content-Type":"application/json"}
     else:O["json"]=R
     async with L.post(f"{CLOB_URL}/books",**O)as X:
      N=int(X.status or 0)
      if N==200:
       Q=await X.read();Y=_orjson.loads(Q)if _orjson is not None else json.loads(Q)
       if Z0(Y,list):
        b=time.time();P=set()
        for r in Y:
         if Z0(r,dict)and r.get("asset_id"):
          i=str(r["asset_id"]);P.add(i);U=r.get("minimum_tick_size")or r.get("tick_size")
          if U:f[i]=str(U);s[i]=b;r["minimum_tick_size"]=str(U)
          M=c._slim_rest_book(r);H[i]=M;d[i]=(b,M);e.pop(i,None);g[i]=b
          if A and i in c._ws_subscribed_tokens:
           if i not in c._ws_raw_levels:c._apply_ws_book_snapshot(i,M.get("bids")or[],M.get("asks")or[],b,from_rest=True)
           else:
            W,V=c._ws_raw_levels[i];aa=max(W.keys())if W else.0;Z=min(V.keys())if V else.0;ac=max((round(float(x.get("price",0)or 0),4)for x in(M.get("bids")or())if float(x.get("size",0)or 0)>0),default=.0);ab=min((round(float(x.get("price",0)or 0),4)for x in(M.get("asks")or())if float(x.get("size",0)or 0)>0),default=.0)
            if abs(aa-ac)>1e-4 or abs(Z-ab)>1e-4:c._apply_ws_book_snapshot(i,M.get("bids")or[],M.get("asks")or[],b,from_rest=True)
        for T in sub_chunk:
         if T not in P:e[T]=b;g[T]=b
        return True,200
    except Z5:pass
    return False,N
  async def j(chunk):
   M,N=await h(chunk)
   if M or(N==429 and"fetch_json"not in c.__dict__):return
   b=[]
   if len(chunk)>50:
    r=[chunk[i:i+50]for i in range(0,len(chunk),50)];O=await asyncio.gather(*(h(sc)for sc in r))
    for sc,(S,T)in zip(r,O):
     if not S and(T!=429 or"fetch_json"in c.__dict__):b.extend(sc)
   else:b=list(chunk)
   if not b:return
   R=time.time()
   for U in range(0,len(b),10):
    x=b[U:U+10];Q=await asyncio.gather(*(c.fetch_json(f"{CLOB_URL}/book?token_id={t}",timeout=min(timeout,2.))for t in x),return_exceptions=True)
    for V,P in zip(x,Q):
     if Z0(P,dict):n(V,P,R)
  o=bool(Z1(c,"riskless_bridge_only",False)and not Z1(c,"single_scan",False));y=200 if o else 400;w=[q[M:M+y]for M in range(0,len(q),y)]
  if len(w)==1:await j(w[0])
  elif o:
   C=asyncio.Semaphore(2)
   async def m(ch):
    async with C:await j(ch)
   await asyncio.gather(*(m(ch)for ch in w))
  else:await asyncio.gather(*(j(ch)for ch in w))
  if len(d)>384:
   for K,_ in sorted(d.items(),key=lambda M:float(M[1][0]))[:-320]:d.pop(K,None)
  return H
 def record_usd_spot_samples(c,now_ts=None):
  d=float(now_ts if now_ts is not None else time.time());c.last_usd_sample_ts=d
  for b in(*DOMINANCE_ASSETS,*METAL_DOMINANCE_ASSETS):
   e=read_shm_usd_anchor(b,d,max_age_sec=2.5);a=e.get("usd_spot");f=str(e.get("source")or"")
   if a and float(a)>0:c.usd_spot_hist.setdefault(b,collections.deque(maxlen=400)).append((d,float(a)));c.usd_direct_flags[b]=f in("shm_chainlink_proxy","shm_coinbase_usd")
 async def update_crypto_spots(c):
  m=time.time();f="%5B"+",".join(f"%22{s}%22"for s in sorted(set(ASSET_BINANCE_SYMBOL.values())))+"%5D";n=await c.fetch_json(f"{BINANCE_URL}/api/v3/ticker/price?symbols={f}",timeout=3.5)
  if Z0(n,list):
   e={v:k for k,v in ASSET_BINANCE_SYMBOL.items()}
   for o in n:
    p=o.get("symbol")
    if p in e:h=e[p];r=float(o["price"]);c.spots[h]=r;c.spot_hist.setdefault(h,collections.deque(maxlen=600)).append((m,r))
  d=await c.fetch_json(f"{BINANCE_FAPI_URL}/fapi/v1/ticker/price?symbol=HYPEUSDT",timeout=2.5)
  if Z0(d,dict)and d.get("price"):
   j=float(d["price"])
   if j>0:c.spots["HYPE"]=j;c.spot_hist.setdefault("HYPE",collections.deque(maxlen=600)).append((m,j))
  c.record_usd_spot_samples(m);b=[a for a in DOMINANCE_ASSETS if a!="HYPE"and(not c.usd_direct_flags.get(a,False)or not c.usd_spot_hist.get(a)or(m-float(c.usd_spot_hist[a][-1][0]))>3.)]
  if b:
   g=await asyncio.gather(*(c.fetch_json(f"https://api.exchange.coinbase.com/products/{a}-USD/ticker",timeout=2.)for a in b));l=time.time()
   for a,q in zip(b,g):
    if Z0(q,dict)and q.get("price"):
     try:
      i=float(q["price"])
      if i>0:c.usd_spot_hist.setdefault(a,collections.deque(maxlen=400)).append((l,i));c.usd_direct_flags[a]=True
     except Z5:pass
 @staticmethod
 def _hist_return_bps(hist,lookback_sec):
  if not hist or len(hist)<2:return.0
  d,b=hist[-1];a=hist[-2][1]
  for c in range(len(hist)-1):
   f,e=hist[c]
   if d-f<=lookback_sec:a=e;break
  return((b-a)/a)*1e4 if a>0 else.0
 def get_return_bps(b,asset,lookback_sec):a=b._hist_return_bps(b.spot_hist.get(asset),lookback_sec);c=b._hist_return_bps(b.usd_spot_hist.get(asset),lookback_sec);return c if abs(c)>abs(a)else a
 async def discover_all_markets(a):
  logger.info("Discovering active Weather (#1), Barrier Hit (#2), Multi-Strike (#4), NegRisk, and Daily Up/Down markets...");z={};K=time.time();from src.polymarket_research.riskless_protocol_v2_expansion import(attach_weather_neg_risk_from_gamma as o,finalize_alpha124_zerofee_acc as aB,flush_alpha124_discovery_stage as j,resolve_weather_effective_end_ts as av)
  def w(sp_w):return av(sp_w,K+86400.)>K
  h=a._strip_gamma_bloat_inplace;p={};T={};ap={};ah=set();R={};b6=bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_zerofee1_mergeable_sweeper",True));ag={}if b6 else None;an=bool(Z1(a,"riskless_bridge_only",False)and not Z1(a,"single_scan",False));bC=asyncio.Semaphore(3 if an else 16)
  async def V(coro):
   async with bC:b=await coro
   if Z0(b,list):
    for c in b:h(c)
   elif Z0(b,dict):h(b)
   return b
  async def f(*coros):return await asyncio.gather(*(V(c)for c in coros))
  S=await f(*(a.fetch_json(f"{GAMMA_URL}/events?tag_slug=weather&closed=false&limit=100&offset={w_off}",timeout=7.)for w_off in(0,100,200,300,400)))
  for bt in S:
   if Z0(bt,list):
    for H in bt:
     h(H);sp=parse_weather_event(H)
     if sp is not None and w(sp):o(sp,H);z[sp.event_id]=sp
  j(a,[e for lst in S if Z0(lst,list)for e in lst],K,nrc_candidates=p);del S;x=[]
  for b8 in range(0,600,100):
   am=await a.fetch_json(f"{GAMMA_URL}/events?closed=false&order=volume24hr&ascending=false&limit=100&offset={b8}",timeout=7.)
   if not Z0(am,list)or not am:break
   for H in am:
    h(H);sp=parse_weather_event(H)
    if sp is not None and w(sp):o(sp,H);z[sp.event_id]=sp
    if Z0(H,dict)and not H.get("negRisk")and len(H.get("markets")or())>=2:x.append(a._slim_raw_gamma_event(H,keep_polytope_text=True))
   j(a,am,K,nrc_candidates=p,cal_found=ap,cal_seen_ids=ah,cry_cl_seen=R,zf_acc=ag)
  aP={sp.series_slug for sp in z.values()if sp.series_slug}
  for bb in HIGH_VOLUME_WEATHER_SERIES:
   if bb in aP:continue
   bS=await a._fetch_series(bb,3,5.)
   if Z0(bS,list):
    for H in bS:
     sp=parse_weather_event(H,series_slug_hint=bb)
     if sp is not None and w(sp):o(sp,H);z[sp.event_id]=sp
  a.weather_events=z;E={};aA=await f(*(a._fetch_series(slug,4,5.5)for _,_,slug in HIT_SERIES),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=hit-price&closed=false&limit=40",timeout=5.5))
  for(M,cg,slug),am in zip(HIT_SERIES,aA[:len(HIT_SERIES)]):
   if Z0(am,list):
    for H in am:
     for r in parse_hit_event(H,M,cg,slug):
      if r.resolved_yes is None and r.end_ts>time.time()+60:E[r.market_id]=r
  try:
   from src.polymarket_research.r3_pure_r0_models import discover_hit_price_events_by_tag as au
   if Z0(aA[-1],list):
    for r in au(aA[-1],existing_market_ids=set(E)):
     if r.end_ts>time.time()+60:E[r.market_id]=r
  except ImportError:pass
  aA=[];a.barrier_rungs=E;ak={}
  for M,slug in STRIKE_SERIES:
   am=await a._fetch_series(slug,5,6.)
   if Z0(am,list):
    for H in am:
     bH=parse_multistrike_event(H,M,slug)
     if bH and bH[0].end_ts>time.time()+60:ak[f"{M}_{H.get('id')}"]=bH
     if Z0(H,dict):
      for bE in parse_binance_terminal_close_event(H):
       if bE.close_ts>K+120:R[bE.market_id]=bE
  a.strike_ladders=ak;X={}
  for M,slug in NEGRISK_SERIES:
   bo=await a._fetch_series(slug,4,6.)
   if Z0(bo,list):
    for H in bo:
     cb=parse_negrisk_bracket_event(H,M,slug)
     if cb and cb[0].end_ts>time.time()+60:X[f"{M}_{int(cb[0].end_ts)}"]=cb
  a.negrisk_ladders=X;al={}
  for M,slug in DAILY_UPDOWN_SERIES:
   bs=await a._fetch_series(slug,3,5.)
   if Z0(bs,list):
    for H in bs:
     bg=parse_daily_updown_event(H,M,slug)
     if bg is not None and bg.end_ts>time.time()+60:al[bg.market_id]=bg
  a.daily_updown_markets=al;aI={}
  for M,slug in ZERO_FEE_PYTH_DAILY_SERIES:
   br=await a._fetch_series(slug,2,5.)
   if Z0(br,list):
    for H in br:
     bf=parse_daily_updown_event(H,M,slug)
     if bf is not None and bf.end_ts>time.time()+60:aI[bf.market_id]=bf
  a.pyth_daily_markets=aI;aj=await f(*(a._fetch_series(slug,3,5.)for _,_,slug in PYTH_HIT_SERIES));U={};d=time.time()
  for(b1,b3,ca),bq in zip(PYTH_HIT_SERIES,aj):
   if Z0(bq,list):
    for H in bq:
     bW=parse_pyth_hit_event(H,b1,b3,ca)
     try:from src.polymarket_research.r3_pure_r0_models import b3_enrich_pyth_rungs as bh;bW=bh(H,bW)
     except ImportError:bW=[]
     for rp in bW:
      if rp.end_ts>d+60:U[rp.market_id]=rp
  aj=[];a.pyth_barrier_rungs=U;az=await f(*(a._fetch_series(slug,3,5.)for _,slug in PYTH_CLOSE_SERIES));Z={}
  for(bl,b9),bp in zip(PYTH_CLOSE_SERIES,az):
   if Z0(bp,list):
    for H in bp:
     a1=parse_pyth_close_event(H,bl,b9)
     if a1 and a1[0].end_ts>d+60:Z[f"{bl}_{H.get('id')}"]=a1
  az=[];a.pyth_close_ladders=Z;aT={};P={};aH={};aa={};m={};C={}
  for b0 in NBA_SERIES_SLUGS:
   a2=await a._fetch_series(b0,40,6.5)
   if Z0(a2,list):
    for H in a2:
     bI=str(H.get("slug")or"").lower()
     if bI.endswith("-exact-margin"):C[bI[:-13]]=H;continue
     m[bI]=H;a8=parse_nba_zero_fee_event(H,now_ts=d)
     if a8 is not None:aT[a8.event_id]=a8
     bK=parse_nba_player_props_from_event(H,now_ts=d)
     if bK is not None:aH[bK.event_id]=bK
     a9=parse_nba_subperiod_and_ext_props(H,now_ts=d)
     if a9 is not None:aa[a9.event_id]=a9
     ar=parse_multi_sport_corridor_event(H,sport_hint="NBA",now_ts=d,skip_nba_fg_zero_fee=True)
     if ar is not None:P[ar.event_id]=ar
  D=[sl for sl in list(m.keys())[:10]if sl not in C]
  if D:
   aF=await f(*(a.fetch_json(f"{GAMMA_URL}/events?slug={sl}-exact-margin",timeout=4.5)for sl in D))
   for cl,a4 in zip(D,aF):
    if Z0(a4,list)and a4:C[cl]=a4[0]
   aF=[]
  O={}
  for cm,ck in m.items():
   cc=C.get(cm)
   if cc is not None:
    bV=build_lp1_nba_exact_margin_bundle(ck,cc)
    if bV is not None and float(bV["end_ts"])>d+60:O[bV["event_id"]]=bV
  a.nba_games=aT;a.nba_prop_slates=aH;a.nba_subperiod_slates=aa;a.lp1_nba_em_bundles=O;v=[(sl_s,sp_t)for sp_t,sl_s in MULTI_SPORT_CORRIDOR_SERIES if sl_s not in NBA_SERIES_SLUGS];aL=await f(*(a._fetch_series(sl_s,25,5.5)for sl_s,_ in v),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=sports&closed=false&order=volume24hr&ascending=false&limit=40",timeout=6.));ai={};g={}
  for(_,aO),bn in zip(v,aL[:len(v)]):
   if Z0(bn,list):
    for H in bn:
     at=parse_multi_sport_corridor_event(H,sport_hint=aO,now_ts=d,skip_nba_fg_zero_fee=True)
     if at is not None:P[at.event_id]=at
     bm=str(H.get("id")or"")
     if bm and(aO in("NFL","CFB","NHL","SOC","MMA","UFC","ESP")or len(H.get("markets")or())>=2):g[bm]=(aO,a._slim_raw_gamma_event(H,keep_polytope_text=True))
     if aO=="NFL":
      bc=build_lp1_nfl_exact_margin_bundle(H,now_ts=d)
      if bc is not None:
       bk=a._resolve_lp1_game_start_ts(H)
       if bk>.0:bc.setdefault("start_ts",bk)
       ai[bc["event_id"]]=bc
  a.lp1_nfl_em_bundles=ai;q=([a._slim_raw_gamma_event(e,keep_polytope_text=True)for e in aL[-1]if Z0(e,dict)]if Z0(aL[-1],list)else[])+x;aL=[];x=[]
  for H in q:
   ab=str(H.get("id")or"")
   if ab and ab not in g and len(H.get("markets")or())>=2:bU=f"{H.get('slug')or''} {H.get('title')or''}".lower();ce="UFC"if("ufc"in bU or"mma"in bU or"fight-night"in bU)else("SOC"if"corner"in bU else"SPORTS");g[ab]=(ce,H)
   if ab and ab not in P:
    at=parse_multi_sport_corridor_event(H,now_ts=d,skip_nba_fg_zero_fee=True)
    if at is not None:P[at.event_id]=at
  a.multisport_raw_events=dict(list(g.items())[:72]);a.multi_sport_games=P;bw=await f(*(a._fetch_series(slug,4,5.)for slug in ZERO_FEE_NEGRISK_SERIES));aU={};n={}
  for a6,aZ in zip(ZERO_FEE_NEGRISK_SERIES,bw):
   if Z0(aZ,list):
    n[a6]=aZ;b_=a6 in("best-ai-company","chinese-ai-1")
    for H in aZ:
     be=parse_zero_fee_negrisk_slate(H,a6,allow_mixed_fees=b_)
     if be is not None and be.end_ts>d+60:aU[be.event_id]=be
  bw=[];a.negrisk_zero_slates=aU;a._release_unused_heap_memory();aq={}
  for bO,bZ in COUNTING_SERIES_HANDLES:
   for ci in(n.get(bO)or[]):
    bX=parse_counting_slate_event(ci,bO,bZ)
    if bX is not None and bX.window_end_ts>d+60:aq[bX.event_id]=bX
  if not(a.single_scan or("fetch_json"in a.__dict__))and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_xtrack1_expanded_handles",True)):await a._discover_xtracker_active_counting_slates(aq,d)
  a.counting_slates=aq;a.fomc_truth_legs=build_fomc_truth_table_legs(n.get("fomc")or[],n.get("fed-3-parlay")or[],sep_2026_realized_action=(os.getenv("PM_SEP_2026_FOMC_ACTION")or"").strip().upper()or None);af=await f(*(a.fetch_json(f"{GAMMA_URL}/events?slug={sl_os}",timeout=5.)for sl_os in OIL_SENATE_SLUGS),a._fetch_series("gas-price-hits-weekly",2,5.),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=gas&closed=false&limit=25",timeout=5.));aG={}
  for sl_os,a5 in zip(OIL_SENATE_SLUGS,af[:len(OIL_SENATE_SLUGS)]):
   if Z0(a5,list)and a5:
    cd=a5[0];aG[sl_os]=cd
    if"pending-oil"in sl_os:
     ad=parse_zero_fee_negrisk_slate(cd,sl_os)
     if ad is not None and ad.end_ts>d+60:a.negrisk_zero_slates[ad.event_id]=ad
  a.oil_senate_truth_legs=build_oil_senate_truth_table_legs(aG);bj=af[-2]if Z0(af[-2],list)else[];bY=af[-1]if Z0(af[-1],list)else[];aE=n.get("us-gas-price-daily")or[];a.gas_events_raw={gk:[a._slim_raw_gamma_event(ge)for ge in(gv or[])[:12]if Z0(ge,dict)]for gk,gv in(("us-gas-price-daily",aE),("gas-price-hits-weekly",bj),("all_gas",aE+bj+bY))};af=[];j(a,[e for lst in n.values()for e in(lst or[])if Z0(e,dict)],d,nrc_candidates=p,zf_acc=ag);del n;aw={int(round(sp.end_ts))for sp in a.daily_updown_markets.values()}|{int(round(rgs[0].end_ts))for rgs in a.strike_ladders.values()if rgs};bT=await f(*(a._fetch_series(h_slug,6,4.5)for h_slug in HOURLY_BINANCE_SERIES.values()));aS={}
  for(b2,h_slug),bR in zip(HOURLY_BINANCE_SERIES.items(),bT):
   if Z0(bR,list):
    for cj in bR:
     bB=parse_daily_updown_event(cj,b2,h_slug)
     if bB is not None and bB.end_ts>d+30 and any(abs(bB.end_ts-te)<=5. for te in aw):aS[bB.market_id]=bB
  a.hourly_12pm_markets=aS;bT=[];ax=datetime.fromtimestamp(d-4.*3600.,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");B=await f(a.fetch_json(f"{GAMMA_URL}/events?tag_id=100350&active=true&closed=false&order=volume24hr&ascending=false&limit=100",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_id=100350&active=true&closed=false&end_date_min={ax}&order=endDate&ascending=true&limit=100",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_id=64&active=true&closed=false&order=volume24hr&ascending=false&limit=100",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_id=64&active=true&closed=false&end_date_min={ax}&order=endDate&ascending=true&limit=100",timeout=5.5),*(a.fetch_json(f"{GAMMA_URL}/events?slug={sl_b}",timeout=5.)for sl_b in BOP_2026_SLUGS));aV=(B[0]if Z0(B[0],list)else[])+(B[1]if Z0(B[1],list)else[]);aR=(B[2]if Z0(B[2],list)else[])+(B[3]if Z0(B[3],list)else[]);ac=list({str(e.get("id")):e for e in aV if Z0(e,dict)and e.get("id")}.values());aY=list({str(e.get("id")):e for e in aR if Z0(e,dict)and e.get("id")}.values());a.soccer_trees=link_and_parse_soccer_regulation_trees(ac,now_ts=d)
  for aD in ac:
   bM=str(aD.get("id")or"")
   if bM and len(aD.get("markets")or())>=2:g.setdefault(bM,("SOC",a._slim_raw_gamma_event(aD,keep_polytope_text=True)))
  for aC in aY:
   bL=str(aC.get("id")or"")
   if bL and len(aC.get("markets")or())>=2:g.setdefault(bL,("ESP",a._slim_raw_gamma_event(aC,keep_polytope_text=True)))
  aQ={}
  for b7 in aY:
   a7=parse_esports_bo3_event(b7,now_ts=d)
   if a7 is not None:aQ[a7.event_id]=a7
  a.esports_bo3_specs=aQ;G={}
  for sl_b,bG in zip(BOP_2026_SLUGS,B[4:]):
   if Z0(bG,list)and bG:G[sl_b]=bG[0]
  a.lp1_bop_legs=build_lp1_bop_2026_truth_legs(G)
  for a3 in list(C.values())+list(G.values()):
   Q=parse_negrisk_convert_event(a3)
   if Q is not None and Q.is_closed_convert_safe and Q.end_ts>d+60:T[Q.event_id]=Q
  del aY,C;B=[];aV=[];aR=[];a._release_unused_heap_memory();F=list(dict.fromkeys(list(LP2_MIDTERM_CORE_SLUGS)+[LP2_TOSSUP_CUBE_SLUG]+list(LP2_TOSSUP_STATE_SLUGS.values())));l=await f(*(a.fetch_json(f"{GAMMA_URL}/events?slug={sl_l2}",timeout=5.)for sl_l2 in F),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=tennis&active=true&closed=false&order=volume24hr&ascending=false&limit=45",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=midterms&active=true&closed=false&order=volume24hr&ascending=false&limit=60",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=politics&active=true&closed=false&order=volume24hr&ascending=false&limit=60",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=geopolitics&active=true&closed=false&order=volume24hr&ascending=false&limit=80",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=oil&active=true&closed=false&order=volume24hr&ascending=false&limit=50",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=ukraine&active=true&closed=false&order=volume24hr&ascending=false&limit=45",timeout=5.5),a.fetch_json(f"{GAMMA_URL}/events?tag_slug=world&active=true&closed=false&order=volume24hr&ascending=false&limit=60",timeout=5.5));i={k_b:a._slim_raw_gamma_event(v_b)for k_b,v_b in G.items()if Z0(v_b,dict)};del G
  for sl_l2,aM in zip(F,l[:len(F)]):
   if Z0(aM,list)and aM and Z0(aM[0],dict):i[sl_l2]=a._slim_raw_gamma_event(aM[0])
  k=len(F);bz=l[k]if Z0(l[k],list)else[];a_=l[k+1]if Z0(l[k+1],list)else[];a0=l[k+2]if Z0(l[k+2],list)else[];bu=l[k+3]if Z0(l[k+3],list)else[];bx=l[k+4]if Z0(l[k+4],list)else[];bA=l[k+5]if Z0(l[k+5],list)else[];aX=l[k+6]if Z0(l[k+6],list)else[];l=[];a._release_unused_heap_memory()
  for bF in a_+a0:
   if Z0(bF,dict):
    bN=str(bF.get("slug")or"").lower()
    if bN.startswith("who-wins-the-senate-pending-")and len(i)<120:i.setdefault(bN,a._slim_raw_gamma_event(bF))
  a.lp2_events_by_slug=i;J=[];bv=build_lp2_house_seats_truth_legs(i)
  if bv:J.append(("LP2_HOUSE_SEATS",bv))
  by=build_lp2_senate_seats_truth_legs(i)
  if by:J.append(("LP2_SENATE_SEATS",by))
  J.extend(build_lp2_pending_senate_conditional_groups(list(i.values()),i.get("which-party-will-win-the-senate-in-2026")));J.extend(build_lp2_tossup_state_implication_groups(i));a.lp2_implication_groups=J
  for bD in i.values():
   I=parse_negrisk_convert_event(bD)
   if I is not None and I.is_closed_convert_safe and I.end_ts>d+60 and len(I.brackets)<=45:T[I.event_id]=I
  aW={}
  for bQ in bz+q:
   if not Z0(bQ,dict):continue
   ba=parse_tennis_retirement_safe_event(bQ,now_ts=d)
   if ba is not None:aW[ba.event_id]=ba
  a.tennis_specs=aW;del bz;j(a,a_+a0+bu+bx+bA+aX,d,nrc_candidates=p,cal_found=ap,cal_seen_ids=ah,zf_acc=ag);del a_,a0,bu,bx,bA,aX;bi=sorted(p.values(),key=lambda s:(not s.is_closed_convert_safe,(s.end_ts-d)>172800.,s.end_ts))[:180];a.negrisk_convert_slates={s.event_id:s for s in bi};a.negrisk_convert_slates.update(T);a.cal1_ladders=ap;aJ=[sl for sl,ev_n in sorted(m.items(),key=lambda kv:_parse_iso_ts(kv[1].get("startTime")or kv[1].get("endDate"))or 9e12)if not sl.endswith("-more-markets")][:12];A=[];y=[]
  for b5,cf in g.values():
   bd=str(cf.get("slug")or"").lower()
   if not bd or any(bd.endswith(sfx)for sfx in("-more-markets","-player-props","-exact-margin")):continue
   if b5 in("NFL","CFB")and len(A)<12:A.append(bd)
   if b5=="NFL"and len(y)<10:y.append(bd)
  N={str(e.get("slug")or"").lower()for e in ac if Z0(e,dict)};ao=[f"{tr.slug_3way}-exact-score"for tr in sorted(a.soccer_trees.values(),key=lambda t:t.end_ts)[:16]if tr.slug_3way and f"{tr.slug_3way}-exact-score"not in N];L=list(dict.fromkeys([f"{sl}-more-markets"for sl in(aJ+A)]+[f"{sl}-player-props"for sl in y]+ao));u=[]
  if L:
   ay=await f(*(a.fetch_json(f"{GAMMA_URL}/events?slug={sl_v4}",timeout=4.5)for sl_v4 in L))
   for aN in ay:
    if Z0(aN,list)and aN and Z0(aN[0],dict):u.append(aN[0])
   ay=[]
  W=(list(m.values())+[ev_m for sp_tm,ev_m in g.values()if sp_tm in("NFL","CFB")]+q+u);a.aff1_bundles={b.event_id:b for b in parse_affine_game_bundle(W,now_ts=d)};del m,W
  for bP in u:
   ch=str(bP.get("slug")or"").lower()
   if ch.startswith("nba-"):
    ae=parse_nba_subperiod_and_ext_props(bP,now_ts=d)
    if ae is not None and ae.event_id not in a.nba_subperiod_slates:a.nba_subperiod_slates[ae.event_id]=ae
  a.soc2_lattices=link_and_parse_soc2_exact_score_lattices(ac+u,now_ts=d);del ac
  for aK in a.soc2_lattices.values():
   if aK.convert_spec is not None and aK.convert_spec.end_ts>d+60:a.negrisk_convert_slates[aK.convert_spec.event_id]=aK.convert_spec
  Y={}
  for b4 in[ev_m for sp_tm,ev_m in g.values()if sp_tm=="NFL"]+u+q:
   if not Z0(b4,dict):continue
   bJ=parse_nfl_player_props_event(b4,now_ts=d)
   if bJ is not None:Y[bJ.event_id]=bJ
  a.nfl_prop_slates=Y;del u,q;a.binance_close_rungs=list(R.values())
  if ag is not None:a.zerofee_general_binaries=aB(ag,d,max_markets=450,daemon=a);a._ws_reactive_bin_metas=list(a.zerofee_general_binaries[:200])
  else:a.zerofee_general_binaries=[];a._ws_reactive_bin_metas=[]
  a.multisport_raw_events=dict(list(g.items())[:72]);del g,i,p,T,ag;a._release_unused_heap_memory();a.last_discovery_ts=time.time();logger.info(f"Discovery complete: {len(a.weather_events)} Weather city-events, {len(a.barrier_rungs)} Barrier Hit rungs, {len(a.strike_ladders)} Multi-Strike ladders, {len(a.negrisk_ladders)} NegRisk ladders, {len(a.daily_updown_markets)} Crypto Daily Up/Down, {len(a.pyth_daily_markets)} Zero-Fee Pyth FX/Metals Daily, {len(a.pyth_barrier_rungs)} Pyth Hit rungs, {len(a.pyth_close_ladders)} Pyth Close ladders, {len(a.nba_games)} NBA games ({len(a.nba_prop_slates)} Prop, {len(a.nba_subperiod_slates)} SubPer, {len(a.lp1_nba_em_bundles)} EM), {len(a.multi_sport_games)} Multi-Sport ({len(a.lp1_nfl_em_bundles)} NFL EM, {len(a.nfl_prop_slates)} NFL Prop, {len(a.aff1_bundles)} AFF1/SUM1), {len(a.soccer_trees)} Soccer trees ({len(a.soc2_lattices)} SOC2 Exact-Score), {len(a.tennis_specs)} Tennis BO3, {len(a.esports_bo3_specs)} Esports BO3, {len(a.lp2_implication_groups)} LP2 DAG groups, {len(a.cal1_ladders)} CAL1 ladders, {len(a.binance_close_rungs)} Binance Close rungs, {len(a.lp1_bop_legs)//2} BOP/Chamber mkts, {len(a.zerofee_general_binaries)} ZeroFee GenBins, {len(a.negrisk_zero_slates)} NegRisk Slates, {len(a.negrisk_convert_slates)} NegRisk Convert slates, {len(a.counting_slates)} Counting slates, {len(a.fomc_truth_legs)//2} FOMC LP mkts, {len(a.oil_senate_truth_legs)//2} Oil-Senate mkts, {len(a.hourly_12pm_markets)} 12PM 1h pairs.")
 async def _discover_xtracker_active_counting_slates(k,cnt_found,now_disc):
  try:
   i=await asyncio.gather(*(asyncio.to_thread(fetch_xtracker_user_stats_sync,h)for h in XTRACKER_ALL_HANDLES),return_exceptions=True);g={}
   for m,l in zip(XTRACKER_ALL_HANDLES,i):
    if Z0(l,dict)and l:g[m]=l
   d={s.slug for s in cnt_found.values()if s.slug};b=[(eslug,hnd)for eslug,hnd in extract_xtracker_active_event_slugs(g)if eslug and eslug not in d][:24]
   if not b:return
   f=await asyncio.gather(*(k.fetch_json(f"{GAMMA_URL}/events?slug={eslug}",timeout=4.5)for eslug,_ in b),return_exceptions=True)
   for(eslug,hnd),c in zip(b,f):
    if not Z0(c,list)or not c or not Z0(c[0],dict):continue
    j=c[0];e=parse_counting_slate_event(j,eslug,hnd)
    if e is not None and e.window_end_ts>now_disc+60:cnt_found[e.event_id]=e
    a=parse_negrisk_convert_event(j)
    if a is not None and a.is_closed_convert_safe and a.end_ts>now_disc+60 and len(a.brackets)<=45:k.negrisk_convert_slates[a.event_id]=a
  except Z5:pass
 @staticmethod
 def extract_zerofee_general_binaries(events,now_ts,max_markets=1200,*,include_neg_risk_subconditions=True):
  n={}
  for y in(events or[]):
   if not Z0(y,dict)or bool(y.get("closed")):continue
   d=Z0(y.get("markets"),list);H=(bool(y.get("negRisk"))or bool(y.get("enableNegRisk")))if d else False
   if H and not include_neg_risk_subconditions:continue
   q=str(y.get("slug")or"").strip().lower();E=y.get("markets")if d else([y]if("conditionId"in y or"clobTokenIds"in y)else[])
   for c in(E or[]):
    if not Z0(c,dict):continue
    if bool(c.get("closed"))or c.get("active")is False or not bool(c.get("enableOrderBook",True)):continue
    M=str(c.get("id")or"").strip()
    if not M or M in("6707502","6707503"):continue
    if str(c.get("umaResolutionStatus")or"").strip().lower()=="disputed":continue
    v=bool(c.get("negRisk"))or H
    if v and not include_neg_risk_subconditions:continue
    J,F=_extract_market_fee_rate(c);L=float(J or.0);P=float(F or 1.);p=str(c.get("feeType")or"").strip().lower();a=(bool(c.get("feesEnabled"))and p!="zero_fees")or(L>1e-9)
    if a:
     if L<=1e-9:z=float(c.get("feeRateBps")or.0);L=(z/1e4)if z>.0 else.02
     g=c.get("outcomePrices");b=[]
     if Z0(g,str)and g.strip().startswith("["):
      try:b=[float(x)for x in json.loads(g)[:2]]
      except Z5:b=[]
     elif Z0(g,(list,tuple)):
      try:b=[float(x)for x in g[:2]]
      except Z5:b=[]
     t=b[0]if len(b)>=2 else.0;s=b[1]if len(b)>=2 else.0;C=float(c.get("yes_ask")or.0);A=float(c.get("no_ask")or.0);D=float(c.get("yes_bid")or.0);B=float(c.get("no_bid")or.0);i=float(c.get("bestAsk")or.0);k=float(c.get("bestBid")or.0)
     if C>.0 and A>.0:e=C+A
     elif i>.0 and k>.0:e=i+(1.-k)
     elif t>.0 and s>.0 and(t+s)<.9995:e=t+s
     else:e=.0
     if D>.0 and B>.0:f=D+B
     elif i>.0 and k>.0:f=k+(1.-i)
     elif t>.0 and s>.0 and(t+s)>1.0005:f=t+s
     else:f=.0
     G=t>=.94 or s>=.94 or(.0<t<=.06)or(.0<s<=.06)or(.94<=k<1.)or(.94<=i<1.)or(.0<i<=.06)
     if not((.0<e<=1.005)or(f>=.995)or G):continue
    m=_parse_clob_tokens(c);I=str(c.get("conditionId")or"").strip()
    if not m or len(m)!=2 or not I.startswith("0x")or len(I)!=66:continue
    o=_parse_iso_ts(c.get("endDate")or y.get("endDate"))or.0
    if o<=now_ts+120.:continue
    O=float(c.get("liquidityNum")or c.get("liquidity")or y.get("liquidity")or.0);w=float(c.get("volume24hr")or y.get("volume24hr")or.0);h=max(.01,(o-now_ts)/86400.);j=(math.log1p(max(.0,w)*4.+max(.0,O))+(.55 if not a else.0)+(.45 if not v else.0)+(.3 if h<=7. else(.12 if h<=30. else.0)));l=(-round(j,4),min(h,30.),-max(w,O));Q="ZF_"if not a else"FB_";u=(Q+(q.split("-")[0]or"GEN").upper()[:8])if q else("ZEROFEE"if not a else"FEEBIN");R={"market_id":M,"condition_id":I,"yes_token":str(m[0]),"no_token":str(m[1]),"yes_token_id":str(m[0]),"no_token_id":str(m[1]),"fee_rate":round(L,6)if a else.0,"fee_exponent":round(P,4),"fees_enabled":a,"is_zero_fee":not a,"volume_24hr":round(max(.0,float(w)),2),"liquidity_usd":round(max(.0,float(O)),2),"holding_rewards_enabled":bool(c.get("holdingRewardsEnabled")or y.get("holdingRewardsEnabled")),"neg_risk":v,"end_ts":float(o),"asset":u,"title":str(c.get("question")or y.get("title")or M)[:96]};N=n.get(I)
    if N is None or l<N[0]:n[I]=(l,R)
  K=sorted(n.values(),key=lambda S:S[0])[:max(1,int(max_markets))];return[r for _,r in K]
 async def open_shadow_position(n,sleeve,dedupe_key,asset_or_city,title,side_label,token_id,fee_rate,p_model,close_ts,extra,tp_target_px=None,prefetched_book=None):
  if is_shadow_sleeve_quarantined(sleeve):return False
  k=[dedupe_key]
  if sleeve=="W2_ENSEMBLE_VALUE"and extra.get("event_id"):k.append(f"W2_EVENT_{extra['event_id']}")
  w=n._try_acquire_keys(*k)
  if not w:return False
  try:
   o=250 if sleeve in("W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK")else 50;u=prefetched_book if(prefetched_book is not None and sleeve not in("W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK"))else await n.fetch_book_after_latency(token_id,latency_ms=o)
   if not u:return False
   g=u.get("asks")or[];s=u.get("bids")or[];m,_=extract_best_bid(s);j=15. if sleeve in("S2_EXACT_TWAP_LOCK","S2_RTDS_EXACT_TWAP_INTEGRATOR","S5M_CHAINLINK_SNIPER","S4H_CHAINLINK_CONVERGENCE","B4_TOUCHED_BARRIER_WICK_LOCK","CM_B2_PYTH_SESSION_NO_LOCK","CM_U1_PYTH_CLOSE_LOCK","TW1_COUNTING_TRUNCATION_AND_BOX","GAS1_AAA_GASOLINE_LOCK","CM_SHOCK_PYTH_CATALYST","W1_LOW_TROUGH_LOCK","W_PRUNE1_DEAD_NO_BOND","W_SOLAR1_POST_2351_LOCK","BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK","API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK","SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","AFF1_FROZEN_SUBPERIOD_COLLAPSE","SOC2_EXACT_SCORE_2D_LATTICE","NFL_PRP1_MILESTONE_AND_MAX_LOCKS","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER")else 20.
   if sleeve in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"):a=.9956
   elif sleeve in("S2_RTDS_EXACT_TWAP_INTEGRATOR","W_PRUNE1_DEAD_NO_BOND","W_SOLAR1_POST_2351_LOCK"):a=.9975
   elif sleeve in("B4_TOUCHED_BARRIER_WICK_LOCK","TW1_COUNTING_TRUNCATION_AND_BOX","GAS1_AAA_GASOLINE_LOCK"):a=.99
   elif sleeve in("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK","SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","AFF1_FROZEN_SUBPERIOD_COLLAPSE","NFL_PRP1_MILESTONE_AND_MAX_LOCKS"):a=.9881
   elif sleeve in("SP2_NBA_ENDGAME_LOCK","SOC2_EXACT_SCORE_2D_LATTICE"):a=.9861
   elif sleeve in("CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK"):a=.9821
   elif sleeve=="W1_LOW_TROUGH_LOCK":a=.9601
   else:a=.98
   h=float((extra or{}).get("fee_exponent",1.));i=BANKROLL_TICKETS["T1000"][sleeve];p=BANKROLL_TICKETS["T100"][sleeve];e=sleeve in DEPTH_CAPPED_TAKER_SLEEVES;d=(walk_l2_book_asks_depth_capped(g,i,p,fee_rate=fee_rate,min_l1_usd=j,max_ask_px=a,fee_exponent=h)if e else walk_l2_book_asks(g,i,fee_rate=fee_rate,min_l1_usd=j,max_ask_px=a,fee_exponent=h))
   if not d.get("filled"):return False
   c=p_model-float(d["eff_px"]);l={"W1_SOLAR_PEAK_LOCK":.035,"W1_LOW_TROUGH_LOCK":.03,"W2_ENSEMBLE_VALUE":.095,"B1_CONVEX_TAIL_YES":.06,"B2_BARRIER_NO_LOCK":.035,"M1_SVI_MAKER_SCALP":.05,"M2_STRIKE_CONVERGENCE":.038,"M4_SHOCK_STRIKE_CATCHUP":.065,"S5M_CHAINLINK_SNIPER":.042,"S4H_CHAINLINK_CONVERGENCE":.042,"U1_DAILY_UPDOWN_LOCK":.04,"S2_EXACT_TWAP_LOCK":.03,"S2_RTDS_EXACT_TWAP_INTEGRATOR":.0025,"W_PRUNE1_DEAD_NO_BOND":.002,"W_SOLAR1_POST_2351_LOCK":.0035,"B4_TOUCHED_BARRIER_WICK_LOCK":.012,"TW1_COUNTING_TRUNCATION_AND_BOX":.01,"GAS1_AAA_GASOLINE_LOCK":.015,"CM_SHOCK_PYTH_CATALYST":.045,"CM_B2_PYTH_SESSION_NO_LOCK":.035,"CM_U1_PYTH_CLOSE_LOCK":.03,"SP2_NBA_ENDGAME_LOCK":.012,"SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK":.012,"SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION":.012,"CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH":.015,"AFF1_FROZEN_SUBPERIOD_COLLAPSE":.012,"SOC2_EXACT_SCORE_2D_LATTICE":.012,"NFL_PRP1_MILESTONE_AND_MAX_LOCKS":.012,"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":.0045,"API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK":.018,"BOND1_UMA_RESOLUTION_CARRY":.0045,"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY":.004}.get(sleeve,.035)
   if c<l:return False
   f={}
   for q,t in BANKROLL_TICKETS.items():
    z=(walk_l2_book_asks_depth_capped(g,t[sleeve],p,fee_rate=fee_rate,min_l1_usd=j,max_ask_px=a,fee_exponent=h)if e else walk_l2_book_asks(g,t[sleeve],fee_rate=fee_rate,min_l1_usd=j,max_ask_px=a,fee_exponent=h))
    if z.get("filled"):f[q]=z
   if not f:return False
   x=time.time();r=f"{sleeve}_{int(x)}_{dedupe_key[-10:]}";b=tp_target_px
   if sleeve=="M1_SVI_MAKER_SCALP"and b is None:b=min(.96,round(float(d["eff_px"])+.05,4))
   elif sleeve=="M4_SHOCK_STRIKE_CATCHUP"and b is None:b=min(.96,round(float(d["eff_px"])+.06,4))
   elif sleeve=="B1_CONVEX_TAIL_YES"and b is None:b=min(.88,round(2.*float(d["vwap"]),4))
   elif sleeve=="S5M_CHAINLINK_SNIPER"and b is None:b=.96
   elif sleeve in("CM_B2_PYTH_SESSION_NO_LOCK","W1_LOW_TROUGH_LOCK")and b is None:b=.985
   elif sleeve in("W1_SOLAR_PEAK_LOCK","B2_BARRIER_NO_LOCK","M2_STRIKE_CONVERGENCE","U1_DAILY_UPDOWN_LOCK")and b is None:b=.98
   y={"position_id":r,"dedupe_key":dedupe_key,"sleeve":sleeve,"asset_or_city":asset_or_city,"title":title,"side":side_label,"token_id":token_id,"fee_rate":fee_rate,"entry_ts":x,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":close_ts,"p_model_entry":round(p_model,4),"entry_eff_px_t1000":d["eff_px"],"entry_vwap_t1000":d["vwap"],"realized_edge_t1000":round(c,4),"entry_best_bid":m,"last_bid":m,"maker_tp_px":b,"tier_fills":f,"extra":extra,"status":"OPEN"};n.open_positions[r]=y
   for v in w:n.entered_keys.add(v)
   n._append_ledger({"event":"SHADOW_ENTRY",**y});logger.info(f"[ENTRY:{sleeve}] {asset_or_city} | {title} ({side_label}) @ eff=${d['eff_px']:.3f} vs p_mod={p_model:.3f} (edge={c:+.3f}, L1=${d['l1_usd']:.0f})");return True
  finally:n._release_inflight_keys(w)
 async def post_shadow_maker_entry(s,sleeve,dedupe_key,asset,title,side_label,token_id,p_model,close_ts,extra,prefetched_book=None,ttl_override_sec=None):
  if is_shadow_sleeve_quarantined(sleeve):return False
  e=sleeve=="W2_MAKER_OVERROUND";f=sleeve=="MKR_REWARD_LOCKED_CARRY";l=sleeve in LOCKED_MAKER_SLEEVES;q=[dedupe_key]
  if e and extra.get("event_id"):q.append(f"W2M_EVENT_{extra['event_id']}")
  D=s._try_acquire_keys(*q)
  if not D:return False
  try:
   A=prefetched_book if prefetched_book is not None else await s.fetch_book_after_latency(token_id,latency_ms=50)
   if not A:return False
   v=A.get("asks")or[];w=A.get("bids")or[];c,n=extract_best_bid(w);o=[float(a["price"])for a in v if float(a.get("price",0))>0 and float(a.get("size",0))>0]
   if not o:
    if l or f:d=1.
    else:return False
   else:d=round(min(o),4)
   if d<=.03 or c<=.0:return False
   if e and((d-c)<.02 or n<10.):return False
   if l:
    if sleeve=="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY":g,k,i,h=.95,.95,.996,.004
    elif sleeve=="BOND1_UMA_RESOLUTION_CARRY":g,k,i,h=.94,.94,.995,.005
    elif sleeve=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":g,k,i,h=.85,.9,.993,.0045
    elif sleeve=="S2_RTDS_EXACT_TWAP_INTEGRATOR":g,k,i,h=.5,.5,.997,.0025
    elif sleeve in("SP2_NBA_ENDGAME_LOCK","SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK"):g,k,i,h=.7,.72,.985,.012
    elif sleeve=="W1_LOW_TROUGH_LOCK":g,k,i,h=.25,.35,.96,.03
    else:g,k,i,h=.25,.35,.94,.035
    if c<g:return False
    F=.001 if c>=.96 else.01;G=.001 if d>.96 else.01;r=(float(extra["resting_bid_override"])if extra.get("resting_bid_override")else(round(c+F,4)if(d-c)>=(2.*F-1e-9)else c));p=min(round(d-G,4),i,round(p_model-h,4));u=.001 if min(r,p)>=.96-1e-9 else.01;b=round(math.floor((min(r,p)+1e-9)/u)*u,4)
    if b<round(c-1e-9,4)or not(k<=b<=i):return False
    j=p_model-b
    if j<h-1e-9:return False
   else:
    if f and extra.get("resting_bid_override"):C=.002 if d>.99 else.005;b=round(min(float(extra["resting_bid_override"]),d-C),4)
    else:x=c+.01 if(d-c)>=.02 else c;b=round(min(x,d-.01),4)
    k=.95 if f else(.14 if e else.18);i=(.994 if p_model>=.999 else.99)if f else(.65 if e else.8)
    if not(k<=b<=i):return False
    j=p_model-b;h=(.006 if p_model>=.999 else.008)if f else(.085 if e else.06)
    if j<h-1e-9:return False
   m=.0 if b>c else round(min(n*.5,60.),2);E=time.time();t=f"MKR_{sleeve}_{int(E)}_{dedupe_key[-10:]}";y=s.spots.get(asset,.0);z={"order_id":t,"dedupe_key":dedupe_key,"sleeve":sleeve,"asset_or_city":asset,"title":title,"side":side_label,"token_id":token_id,"resting_bid":b,"best_bid_at_post":c,"best_ask_at_post":d,"l1_bid_usd":n,"queue_ahead_usd":m,"p_model_at_post":round(p_model,4),"maker_edge_at_post":round(j,4),"spot_at_post":y,"created_ts":E,"created_utc":datetime.now(timezone.utc).isoformat(),"close_ts":close_ts,"ttl_override_sec":ttl_override_sec,"extra":extra};s.pending_maker_orders[t]=z
   for B in D:s.entered_keys.add(B)
   s._append_ledger({"event":"SHADOW_MAKER_POST",**z});logger.info(f"[MAKER_POST:{sleeve}] {asset} | {title} ({side_label}) resting_bid=${b:.3f} (ask=${d:.3f}, q_ahead=${m:.0f}, p_mod={p_model:.3f}, edge={j:+.3f})");return True
  finally:s._release_inflight_keys(D)
 async def manage_pending_maker_orders(k):
  Q=time.time();aJ=datetime.now(timezone.utc);m=("fetch_json"not in k.__dict__)and(not k.single_scan)and bool(k.pending_maker_orders);o={};D={}
  if m:
   V=[];G=[];aa=set()
   for _m in k.pending_maker_orders.values():
    bf=str(_m.get("sleeve")or"");bl=str(_m.get("token_id")or"");bi=Q-float(_m.get("created_ts")or.0);a2=float(_m.get("close_ts")or.0)-Q;bj=_m.get("extra")or{}
    if bl and bi>=.35:V.append(bl)
    aj=bf=="MKR_REWARD_LOCKED_CARRY";a4=bf in LOCKED_MAKER_SLEEVES
    if(bf in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER")or aj):
     aT=str(bj.get("opp_token_id")or"");aX=30. if(aj and a2>9e2)else 12.
     if aT and(Q-float(_m.get("_last_opp_chk_ts")or.0))>=aX:V.append(aT)
    if a4 or aj:
     aM=str(bj.get("condition_id")or"");aS=float(k._last_trade_tape_chk_ts.get(aM)or.0);a5=45. if(aj and a2>9e2)else 12.
     if aM and aM not in aa and(Q-aS)>=a5:aa.add(aM);G.append((aS,a2,aM))
   if V:o=await k.fetch_books_batch(V,timeout=3.)
   if G:
    G.sort(key=lambda r:(r[0],r[1]));S=[cid for _,_,cid in G[:16]]
    for a3 in S:k._last_trade_tape_chk_ts[a3]=Q
    aY=await asyncio.gather(*(k.fetch_json(f"{DATA_API_URL}/trades?market={cid}&limit=15",timeout=3.)for cid in S));D={cid:tr for cid,tr in zip(S,aY)}
  for bb,g in list(k.pending_maker_orders.items()):
   h=g["sleeve"];t=h=="W2_MAKER_OVERROUND";i=h=="MKR_REWARD_LOCKED_CARRY";v=h in LOCKED_MAKER_SLEEVES;ao=g["asset_or_city"];aH=g["token_id"];d=float(g["resting_bid"]);ax=float(g["close_ts"]);W=ax-Q;aP=Q-float(g["created_ts"]);x=dict(g.get("extra")or{});aG=float(x.get("strike")or.0);am=bool(x.get("is_downward"));C=g["side"];aL=(C=="YES"and not am)or(C=="NO"and am)
   def u(ord_obj):
    k.entered_keys.discard(ord_obj["dedupe_key"]);a=(ord_obj.get("extra")or{}).get("event_id")
    if a and ord_obj.get("sleeve")=="W2_MAKER_OVERROUND":k.entered_keys.discard(f"W2M_EVENT_{a}")
   y=g.get("ttl_override_sec")
   if h in("SP2_NBA_ENDGAME_LOCK","SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK"):s=20.;q=float(y)if y is not None else 45.
   elif h in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"):s=60. if h=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"else 90.;q=float(y)if y is not None else 1800.
   elif h in("W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK"):s=6e2;q=float(y)if y is not None else 3600.
   elif h=="S2_RTDS_EXACT_TWAP_INTEGRATOR":s=2.;q=float(y)if y is not None else 15.
   else:s=6e2 if i else(9e2 if y is not None else(3600. if t else 7200.));q=float(y)if y is not None else(7200. if i else(2700. if t else 1800.))
   if W<=s or aP>=q:k.pending_maker_orders.pop(bb,None);u(g);k._append_ledger({"event":"SHADOW_MAKER_CANCEL","reason":"TTL_OR_EXPIRY",**g});continue
   b=None;f=float(g["p_model_at_post"])
   if h in("W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK"):
    T=str(x.get("event_id")or"");F=k.weather_events.get(T)
    if F is not None:
     aQ=f"{F.icao}_{F.obs_date.isoformat()}";L=(k.metar_cache.get(aQ)or(.0,[]))[1];aq=(k.ensemble_cache.get(F.icao)or(.0,{}))[1];be=(k.taf_cache.get(F.icao)or(.0,{}))[1]
     if L or aq:
      P=compute_weather_probabilities(F,aJ,L,aq,forecast_sigma_base_c=k.weather_sigma_c,taf_extreme_c=(be or{}).get(F.metric));E=str(x.get("market_id")or"")
      for ap,aE in enumerate(F.buckets):
       if str(aE.market_id)==E and ap<len(P["probs"]):f=float(P["probs"][ap]);break
      if P.get("convective_cold_pool"):b="CONVECTIVE_COLD_POOL"
      elif not P.get("is_solar_lock"):b="SOLAR_LOCK_INVALIDATED"
      elif(f-d)<.02:b="ADVERSE_METAR_OR_EDGE_DECAY"
   elif h in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER")or i:
    f=(float(g.get("p_model_at_post")or 1.)if i else(float(g.get("p_model_at_post")or.998)if h=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"else 1.));ag=float(x.get("expiration_ts")or.0)
    if h in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY")and ag>.0 and Q>=ag:b="UMA_LIVENESS_EXPIRED_CANCEL"
    N=str(x.get("opp_token_id")or"");aC=30. if(m and i and W>9e2)else 12.
    if b is None and N and(Q-float(g.get("_last_opp_chk_ts")or.0))>=aC:
     g["_last_opp_chk_ts"]=Q;ab=(o.get(N)if m else await k.fetch_json(f"{CLOB_URL}/book?token_id={N}",timeout=2.5))
     if ab:
      at,_=extract_best_bid(ab.get("bids")or[]);aD=(.008 if h=="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"else(.03 if(h=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"or i)else.012))
      if at>aD:b="UMA_COMPLEMENT_DISPUTE_BID"
    if b is None and h in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"):
     ac=(o.get(aH)if m else await k.fetch_json(f"{CLOB_URL}/book?token_id={aH}",timeout=2.5))
     if ac:
      ah=[float(a["price"])for a in(ac.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]
      if ah and min(ah)<min(.9,d-.03):b="UMA_WIN_BOOK_SHOCK_COLLAPSE"
   elif h=="SP2_NBA_ENDGAME_LOCK":
    Y=k.nba_games.get(str(x.get("event_id")or""))
    if Y is not None and k.live_nba_board:
     ak=match_nba_live_game(Y,k.live_nba_board)
     if ak is not None:
      a6,a8,a9=ak;aA=[c for c in evaluate_nba_endgame_locks(Y,a6,a8,a9)if c["leg"].token_id==aH]
      if not aA:b="NBA_ENDGAME_LOCK_INVALIDATED"
      else:f=float(aA[0]["p_lock"])
   elif t:
    T=str(x.get("event_id")or"");F=k.weather_events.get(T)
    if F is not None:
     aQ=f"{F.icao}_{F.obs_date.isoformat()}";L=(k.metar_cache.get(aQ)or(.0,[]))[1];aq=(k.ensemble_cache.get(F.icao)or(.0,{}))[1]
     if L or aq:
      P=compute_weather_probabilities(F,aJ,L,aq,forecast_sigma_base_c=k.weather_sigma_c);E=str(x.get("market_id")or"")
      for ap,aE in enumerate(F.buckets):
       if str(aE.market_id)==E and ap<len(P["probs"]):f=float(P["probs"][ap]);break
      if P.get("convective_cold_pool"):b="CONVECTIVE_COLD_POOL"
      elif(f-d)<.045:b="ADVERSE_METAR_OR_EDGE_DECAY"
   elif h=="S2_RTDS_EXACT_TWAP_INTEGRATOR":f=float(g.get("p_model_at_post")or.9995)
   else:
    M=k.spots.get(ao,.0);U=float(g.get("spot_at_post")or.0)
    if M>0 and aG>0:aW=evaluate_svi_digital_fair_value(ao,M,aG,W,is_downward=am,now_ts=Q);f=float(aW["p_yes"]if C=="YES"else aW["p_no"])
    if M>0 and U>0:
     ay=((M-U)/U)*1e4
     if(aL and ay<-20.)or((not aL)and ay>20.):b="ADVERSE_SPOT_IMPULSE"
    if b is None and M>0 and aG>0 and(f-d)<.035:b="SVI_EDGE_DECAY"
   bk=None;e=False
   if b is not None:
    if aP>=.35:
     aF=(o.get(aH)if m else await k.fetch_json(f"{CLOB_URL}/book?token_id={aH}",timeout=2.5))
     if aF:
      X=[float(a["price"])for a in(aF.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]
      if X and min(X)<=d and(b!="UMA_WIN_BOOK_SHOCK_COLLAPSE"and(h not in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY")or min(X)>=max(.85,d-.05))):bk=aF;e=True
    if not e:k.pending_maker_orders.pop(bb,None);u(g);k._append_ledger({"event":"SHADOW_MAKER_CANCEL","reason":b,**g});continue
   if not e:
    av=.5 if y is not None else(4. if v else 10.)
    if aP<av:continue
    bk=(o.get(aH)if m else await k.fetch_json(f"{CLOB_URL}/book?token_id={aH}",timeout=3.))
   if not bk:continue
   aw=bk.get("asks")or[];I=[float(a["price"])for a in aw if float(a.get("price",0))>0 and float(a.get("size",0))>0];j=min(I)if I else 1.
   if(h in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY")and I and j<max(.85,d-.05)):k.pending_maker_orders.pop(bb,None);u(g);k._append_ledger({"event":"SHADOW_MAKER_CANCEL","reason":"UMA_WIN_BOOK_SHOCK_COLLAPSE",**g});continue
   l=(sum(float(a["size"])for a in aw if.0<float(a.get("price",0))<=d+1e-9 and float(a.get("size",0))>0)if I and j<=d else.0)
   if l<=.0 and(v or i):
    A=str(x.get("condition_id")or"");ar=float(k._last_trade_tape_chk_ts.get(A)or.0);B=None
    if m:B=D.get(A)
    elif A and(Q-ar)>=12.:k._last_trade_tape_chk_ts[A]=Q;B=await k.fetch_json(f"{DATA_API_URL}/trades?market={A}&limit=15",timeout=3.)
    if Z0(B,list)and B:
     O=set(g.get("_seen_trade_keys")or[]);ae=str(x.get("opp_token_id")or"");au=int(float(g.get("last_repeg_ts")or g["created_ts"]))+2;an=.0
     for tr in B:
      a1=int(float(tr.get("timestamp")or 0))
      if a1<au:continue
      bc=f"{tr.get('transactionHash')or''}_{a1}_{tr.get('asset')or''}_{tr.get('size')or''}_{tr.get('price')or''}"
      if bc in O:continue
      aU=str(tr.get("asset")or"");aR=float(tr.get("price")or.0);a_=float(tr.get("size")or.0)
      if a_<=.0 or aR<=.0:continue
      if(aU==aH and aR<=d+1e-6)or(ae and aU==ae and aR>=(1.-d)-1e-6):O.add(bc);an+=a_
     if O:g["_seen_trade_keys"]=list(O)[-30:]
     if an>.0:l=an;j=d;x["filled_via_trade_tape"]=True
   if(l<=.0 and(v or i)and(Q-float(g.get("last_repeg_ts")or g["created_ts"]))>=15. and W>=180.):
    n,ad=extract_best_bid(bk.get("bids")or[])
    if n>d+1e-6:
     if i:z=.994 if f>=.999 else.99;w=.006 if f>=.999 else.008;Z=.002 if j>.99 else.005
     elif h=="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY":z,w,Z=.996,.004,(.001 if j>.96 else.01)
     elif h=="BOND1_UMA_RESOLUTION_CARRY":z,w,Z=.995,.005,(.001 if j>.96 else.01)
     elif h=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER":z,w,Z=.993,.0045,(.001 if j>.96 else.01)
     else:z,w,Z=.0,1.,.01
     if z>.0:
      a0=.001 if n>=.96 else.01;aK=(round(n+a0,4)if(j-n)>=(a0+Z-1e-9)else n);aI=min(round(j-Z,4),z,round(f-w,4));aB=.001 if min(aK,aI)>=.96-1e-9 else.01;J=round(math.floor((min(aK,aI)+1e-9)/aB)*aB,4)
      if(J>d+1e-6 and J>=round(n-1e-9,4)and J<=z+1e-9 and(f-J)>=w-1e-9):a7=d;g["resting_bid"]=J;g["l1_bid_usd"]=ad;g["queue_ahead_usd"]=.0 if J>n+1e-6 else round(min(ad*.5,60.),2);g["maker_edge_at_post"]=round(f-J,4);g["last_repeg_ts"]=Q;k._append_ledger({"event":"SHADOW_MAKER_POST",**g});logger.info(f"[MAKER_OUTBID_REPEG:{h}] {ao} | {g['title']} ({C}) ${a7:.3f} -> ${J:.3f} (outbid=${n:.3f}, ask=${j:.3f})");continue
   if l>.0:
    K=float(g.get("queue_ahead_usd")or.0);ai=K/max(.01,d);p=l-ai
    if e:p=max(p,l,BANKROLL_TICKETS["T5000"][h]/max(.01,d))
    elif p<5.:g["queue_ahead_usd"]=round(max(.0,K-l*d),2);continue
    k.pending_maker_orders.pop(bb,None);al=max(.0,float(x.get("maker_rebate_ps")or.0));H=round(max(.01,d-al),6);af={}
    for aO,bd in BANKROLL_TICKETS.items():az=bd[h];aN=az/d;sh=round(min(aN,p),4);aZ=round(sh*H,2);af[aO]={"filled":True,"best_ask":round(j,4),"vwap":d,"eff_px":H,"slip_cents":.0,"spent_usd":aZ,"fee_usd":round(-sh*al,4),"shares":sh,"fill_ratio":round(min(1.,aZ/max(.01,az)),4),"l1_usd":g.get("l1_bid_usd",50.),"levels":1}
    aV=f"{h}_{int(Q)}_{g['dedupe_key'][-10:]}"
    if v or i or h in("BOND1_UMA_RESOLUTION_CARRY","SP2_NBA_ENDGAME_LOCK"):R=None
    elif h in("W1_SOLAR_PEAK_LOCK","W1_LOW_TROUGH_LOCK"):R=.985
    elif t:R=min(.95,round(max(d+.07,f-.015),4))
    else:R=min(.96,round(d+.05,4))
    if e:x["adverse_fill_during_cancel_window"]=True;x["adverse_trigger"]=b
    bg={"position_id":aV,"dedupe_key":g["dedupe_key"],"sleeve":h,"asset_or_city":ao,"title":g["title"],"side":C,"token_id":aH,"fee_rate":.0,"entry_ts":Q,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":ax,"p_model_entry":round(f,4),"entry_eff_px_t1000":H,"entry_vwap_t1000":d,"realized_edge_t1000":round(f-H,4),"entry_best_bid":d,"last_bid":d,"maker_tp_px":R,"tier_fills":af,"extra":x,"status":"OPEN"};k.open_positions[aV]=bg;k._append_ledger({"event":"SHADOW_ENTRY",**bg});ba=f"${R:.3f}"if R is not None else"HOLD_SETTLE";logger.info(f"[MAKER_FILLED:{h}] {ao} | {bg['title']} ({C}) @ resting=${d:.3f} -> TP={ba} (p_mod={f:.3f}, adverse={e})")
 async def scan_weather_markets(c,opps_out):
  from src.polymarket_research.riskless_protocol_v2_expansion import resolve_weather_effective_end_ts as j;M=datetime.now(timezone.utc);bq=time.time();B=[]
  for bj in list(c.weather_events.values()):
   bp=j(bj,bq+86400.)
   if bp<=bq:c.weather_events.pop(bj.event_id,None);continue
   try:bs=M.astimezone(safe_zoneinfo(bj.tz_name))
   except Z5:bs=M
   if(bj.obs_date-bs.date()).days>1 and not c.single_scan:continue
   B.append((0 if bs.date()>=bj.obs_date else 1,bp,bj))
  B.sort(key=lambda r:(r[0],r[1]))
  for _,_,d in B[:45]:
   f=time.time();e=j(d,f+86400.)
   if e<=f:c.weather_events.pop(d.event_id,None);continue
   aq=not c.single_scan and is_shadow_sleeve_quarantined("W2_ENSEMBLE_VALUE")and is_shadow_sleeve_quarantined("W2_MAKER_OVERROUND")
   if aq:
    try:at=M.astimezone(safe_zoneinfo(d.tz_name))
    except Z5:at=M
    ac=at.date()>=d.obs_date
   else:ac=True
   if aq and not ac:bn=max(1,len(d.buckets));I=[round(1./bn,4)]*len(d.buckets);l={"is_solar_lock":False,"locked_bucket_idx":None,"p_locked_bucket":.0,"obs_count":0,"latest_temp_c":None,"running_ext_c":None,"peak_iqr_c":None,"cooling_cushion_c":.0,"convective_cold_pool":False,"probs":I}
   else:
    aV=f"{d.icao}_{d.obs_date.isoformat()}";L=c.metar_cache.get(aV);bb=compute_adaptive_metar_poll_ttl(d.icao,L[1]if L else None,M)
    if L is None or(f-L[0])>=bb:aw=await asyncio.to_thread(fetch_metar_observations_sync,d.icao,d.obs_date,d.tz_name);c.metar_cache[aV]=(f,aw)
    else:aw=L[1]
    X=c.taf_cache.get(aV)
    if X is None or(f-X[0])>=1800.:aB=await asyncio.to_thread(fetch_taf_extremes_sync,d.icao,d.obs_date,d.tz_name);c.taf_cache[aV]=(f,aB)
    else:aB=X[1]
    K=c.ensemble_cache.get(d.icao);bm=1500. if(K and K[1])else 60.
    if K is None or(f-K[0])>=bm:
     async with c._open_meteo_sem:aU=await asyncio.to_thread(fetch_live_ensemble_hourly_sync,d.lat,d.lon);await asyncio.sleep(.18)
     c.ensemble_cache[d.icao]=(f,aU)
    else:aU=K[1]
    if not aU and not aw:continue
    l=compute_weather_probabilities(d,M,aw,aU,forecast_sigma_base_c=c.weather_sigma_c,taf_extreme_c=(aB or{}).get(d.metric));I=l["probs"]
   e=j(d,f+86400.)
   if l["is_solar_lock"]and l["locked_bucket_idx"]is not None:
    h=d.buckets[l["locked_bucket_idx"]];v=l["p_locked_bucket"];aS=float(Z1(h,"fee_rate",.0)or.0);y=d.metric=="LOW";m="W1_LOW_TROUGH_LOCK"if y else"W1_SOLAR_PEAK_LOCK";E=.96 if y else.94;aj=.03 if y else.035;aC=f"W1LOW_{d.event_id}_{h.market_id}"if y else f"W1_{d.event_id}_{h.market_id}";bk=await c.fetch_json(f"{CLOB_URL}/book?token_id={h.yes_token}",timeout=3.5)
    if bk:
     z=walk_l2_book_asks_depth_capped(bk.get("asks")or[],BANKROLL_TICKETS["T1000"][m],BANKROLL_TICKETS["T100"][m],fee_rate=aS,min_l1_usd=(15. if y else 20.),max_ask_px=E+1e-4);P,aZ=extract_best_bid(bk.get("bids")or[]);c._record_market_telemetry(key=f"W1_LOCK_{d.event_id}_{h.market_id}",min_interval_sec=45.,now_ts=f,sig=(z.get("eff_px"),P,round(float(v),3)),payload={"type":"WEATHER_SOLAR_LOCK_SNAP","sleeve":m,"event_id":d.event_id,"city":d.city,"icao":d.icao,"metric":d.metric,"obs_date":d.obs_date.isoformat(),"bucket":h.label,"obs_count":l["obs_count"],"running_ext_c":l["running_ext_c"],"cushion_c":l["cooling_cushion_c"],"p_lock":v,"ask_eff":z.get("eff_px")if z.get("filled")else None,"bid":P if P>0 else None,"l1_usd":z.get("l1_usd",.0)});aK={"event_id":d.event_id,"market_id":h.market_id,"condition_id":h.condition_id,"opp_token_id":h.no_token,"icao":d.icao,"metric":d.metric,"obs_date":d.obs_date.isoformat(),"bucket_label":h.label,"running_ext_c":l["running_ext_c"],"cooling_cushion_c":l["cooling_cushion_c"]};az=False
     if z.get("filled")and.52<=z["eff_px"]<=E:
      av=v-z["eff_px"];opps_out.append({"sleeve":m,"market":f"{d.city} ({d.icao}) {d.metric} {d.obs_date} -> {h.label}","ask_vwap":z["eff_px"],"p_model":v,"net_edge":round(av,4),"l1_usd":z["l1_usd"]})
      if av>=aj:
       br=Z1(h,"neg_risk",None);ab=GLOBAL_GOVERNANCE_MANAGER.snapshot;ag=bool((ab.get("directional")or{}).get("riskless_only_mode",False)or(ab.get("riskless_boxes")or{}).get("strict_pure_riskless_mode",False));w=True
       if ag:
        try:R=datetime.fromtimestamp(f,tz=safe_zoneinfo(d.tz_name)).date()
        except Z5:R=d.obs_date
        aX=(c.by_sleeve.get(m)if Z2(c,"by_sleeve")else None)or{};w=(R>d.obs_date and int(l.get("rem_hours_count",1)or 0)==0 and not bool(l.get("has_corrected_obs"))and not bool(l.get("has_oracle_contradiction"))and int(aX.get("losses",0)or 0)==0 and float(v)>=1.)
       if(w and float(v)>=(1. if ag else.985)and br is not None and(e-f)<=86400.):ay=await c.fetch_json(f"{CLOB_URL}/book?token_id={h.no_token}",timeout=2.5);c.emit_live_single_leg_lock_candidate(sleeve_source=m,asset=f"{d.city}_{d.icao}",dedupe_key=aC,token_id=h.yes_token,opp_token_id=h.no_token,market_id=h.market_id,condition_id=h.condition_id,side_label="YES",display_label=f"{d.city} {d.metric} [{h.label}]",bk_win=bk,bk_opp=ay if Z0(ay,dict)else None,fee_rate=aS,fee_exponent=1.,neg_risk=bool(br),close_ts=e,now_ts=f,max_lock_eff_px=E,max_opp_bid=.045,hold_to_maturity=True,p_model=float(v))
       az=await c.open_shadow_position(sleeve=m,dedupe_key=aC,asset_or_city=f"{d.city}_{d.icao}",title=f"{d.title} [{h.label}]",side_label="YES",token_id=h.yes_token,fee_rate=aS,p_model=v,close_ts=e,extra=aK,prefetched_book=bk)
     if(not az and not l.get("convective_cold_pool")and(e-f)>9e2 and.25<=P<=E and(v-P)>=aj):
      bd=await c.post_shadow_maker_entry(sleeve=m,dedupe_key=aC,asset=f"{d.city}_{d.icao}",title=f"{d.title} [{h.label}]",side_label="YES",token_id=h.yes_token,p_model=v,close_ts=e,extra=aK,prefetched_book=bk)
      if bd and not z.get("filled"):opps_out.append({"sleeve":m,"market":f"[MAKER] {d.city} ({d.icao}) {d.metric} {d.obs_date} -> {h.label}","ask_vwap":P,"p_model":v,"net_edge":round(v-P,4),"l1_usd":aZ,"close_ts":e})
   aA=f"W3_SLATE_{d.event_id}";aN=float(c._last_w3_slate_chk_ts.get(d.event_id)or.0);aP=45. if(d.series_slug in HIGH_VOLUME_WEATHER_SERIES or(e-f)<=21600.)else 120.
   if(aA not in c.entered_keys and aA not in c.inflight_keys and len(d.buckets)>=3 and(c.single_scan or(f-aN)>=aP)):
    c._last_w3_slate_chk_ts[d.event_id]=f;bv=[b_i.yes_token for b_i in d.buckets]+[b_i.no_token for b_i in d.buckets];aL=await c.fetch_books_batch(bv,timeout=3.);g={};o={}
    for b_i in d.buckets:
     N=aL.get(b_i.yes_token);s=aL.get(b_i.no_token);af={}
     if N:
      o[b_i.market_id]=N;aQ=sorted([(float(a["price"]),float(a["size"]))for a in(N.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0],key=lambda x:x[0])
      if aQ:af["ask_yes"]=aQ[0][0];af["ask_yes_shares"]=aQ[0][1]
     if s:
      aR=sorted([(float(a["price"]),float(a["size"]))for a in(s.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0],key=lambda x:x[0])
      if aR:af["ask_no"]=aR[0][0];af["ask_no_shares"]=aR[0][1]
     if af:g[b_i.market_id]=af
     if(s and int(l.get("obs_count")or 0)>=1 and l.get("running_ext_c")is not None and not l.get("has_corrected_obs")and not l.get("has_oracle_contradiction")and not(int(l.get("rem_hours_count",0)or 0)>0 and l.get("has_maintenance_obs"))and(e-f)>3e2):
      from src.polymarket_research.riskless_protocol_v2_expansion import classify_weather_station_oracle_rule as Y;aM=Y(d.icao,unit=b_i.unit,rules_text=str(Z1(d,"rules_text","")or""));ap=float(l["running_ext_c"]);aH=(.55 if(bool(aM.get("prefer_body_integer_c"))or int(l.get("rem_hours_count",0)or 0)>0)else.05);ai=celsius_to_market_int(ap-aH,b_i.unit);au=celsius_to_market_int(ap+aH,b_i.unit);a8=((d.metric=="HIGH"and b_i.high_bound<=ai-2)or(d.metric=="LOW"and b_i.low_bound>=au+2))
      if a8:
       ax=((ai-b_i.high_bound)if d.metric=="HIGH"else(b_i.low_bound-au));a7=((ax*(5./9.))if str(Z1(b_i,"unit","")or"").upper()=="F"else float(ax));C=bool(Z1(d,"dual_source_wu_metar_verified",False)is True or l.get("dual_source_wu_metar_verified")is True or l.get("wu_verified")is True or(int(l.get("obs_count")or 0)>=1 and a7>=2.5 and not l.get("has_corrected_obs")and not l.get("has_oracle_contradiction")));bf,_=extract_best_bid(s.get("bids")or[]);bt=float(af.get("ask_no",1.)or 1.);T=False
       if float(Z1(b_i,"rewards_min_size",.0)or.0)>.0:
        F=Z1(c,"_live_token_balances",None);U=(float(F.get(b_i.no_token,.0)or.0)if Z0(F,dict)else None);aD=Z0(F,dict)and bool(Z1(c,"enable_live_signal_emit",False));ad=evaluate_locked_market_reward_carry(1.,bf,bt,float(b_i.rewards_min_size),float(b_i.rewards_max_spread),float(Z1(b_i,"fee_rate",.0)or.0),held_inventory_shares=U,daily_reward_pool_usd=Z1(b_i,"rewards_daily_rate",None),strict_live_params=aD)
        if ad.get("eligible"):
         opps_out.append({"sleeve":"MKR_REWARD_LOCKED_CARRY","market":f"{d.city} ({d.icao}) Dead NO[{b_i.label}] @ ${ad['resting_bid']:.3f}","ask_vwap":ad["resting_bid"],"p_model":1.,"net_edge":ad["carry_edge"],"l1_usd":50.,"close_ts":e});await c.post_shadow_maker_entry("MKR_REWARD_LOCKED_CARRY",f"MKR_RW_W_{b_i.market_id}",f"{d.city}_{d.icao}",f"{d.title} [Dead NO {b_i.label}]","NO",b_i.no_token,1.,e,{"market_id":b_i.market_id,"condition_id":b_i.condition_id,"opp_token_id":b_i.yes_token,"resting_bid_override":ad["resting_bid"],"inventory_ask":ad.get("inventory_ask"),"two_sided_required":bool(ad.get("two_sided_required",False))},prefetched_book=s)
         if(is_reward_locked_carry_live_ready(c,1.,min_reward_shares=float(b_i.rewards_min_size or.0),resting_bid_px=float(ad["resting_bid"]))and not(bool(ad.get("two_sided_required"))and(U is None or U<float(b_i.rewards_min_size or.0)))and Z1(b_i,"neg_risk",None)is not None and N is not None):aG=max(.0,float(Z1(b_i,"fee_rate",.0)or.0));bh=max(1.,float(Z1(b_i,"fee_exponent",1.)or 1.));an=float(ad["resting_bid"]);a6=round(.2*aG*((an*(1.-an))**bh),5)if aG>.0 else.0;T=bool(c.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_REWARD_LOCKED_CARRY",asset=f"{d.city}_{d.icao}",dedupe_key=f"MKR_RW_W_{b_i.market_id}",pair_dedupe_key=f"MKR_RW_WPAIR_{b_i.market_id}",token_id=b_i.no_token,opp_token_id=b_i.yes_token,market_id=b_i.market_id,condition_id=b_i.condition_id,side_label="NO",display_label=f"{d.city} Reward Carry NO[{b_i.label}]",bk_win=s,bk_opp=N,neg_risk=bool(b_i.neg_risk),close_ts=float(e),now_ts=f,min_resting_bid=.94,max_resting_bid=.994,min_maker_edge=.006,max_opp_bid=.03,hold_to_maturity=True,p_model=1.,target_bid_px=an,maker_rebate_ps=a6,event_id=str(d.event_id)))
       Z=Z1(b_i,"question_index",None)
       if Z is None and d.event_id:
        a1=Z1(c,"negrisk_convert_slates",{}).get(str(d.event_id))
        if a1 is not None:
         for aT in Z1(a1,"brackets",()):
          if(str(aT.get("market_id")or"")==str(b_i.market_id)or(b_i.condition_id and str(aT.get("condition_id")or"")==str(b_i.condition_id)))and aT.get("question_index")is not None:Z=int(aT["question_index"]);break
       if Z is not None and d.event_id:c.__dict__.setdefault("_ws_dead_q_by_event",{}).setdefault(str(d.event_id),set()).add(int(Z))
       if(not c.single_scan and C and Z1(b_i,"neg_risk",None)is not None and N is not None and 120.<=(e-f)<=28800.):
        be=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes")or{};aW={str(x)for x in(be.get("paused_riskless_sleeves")or())};am=((be.get("enable_wprune1_weather_maker_live",False)is True)and not is_shadow_sleeve_quarantined("W_PRUNE1_DEAD_NO_BOND")and"W_PRUNE1_DEAD_NO_BOND"not in aW);ah=c.__dict__.setdefault("_last_wprune_ws_reg_ts",{})
        if(f-float(ah.get(b_i.market_id,.0)or.0))>=3e2:ah[b_i.market_id]=f;from src.polymarket_research.riskless_protocol_v2_expansion import emit_wprune_clinch_watch_if_allowed as aa;aa(c,{"box_id":f"CLINCH_WS_WPRUNE_{b_i.market_id}","dedupe_key":f"W_PRUNE1_{b_i.market_id}","pair_dedupe_key":f"W_PRUNE1_MKR_{b_i.market_id}","box_type":"CLINCH_WATCHLIST_REG","ts_unix":round(f,3),"asset":f"{d.city}_{d.icao}","event_id":str(d.event_id),"sleeve_source":"W_PRUNE1_DEAD_NO_BOND","expiry_ts":float(e),"rem_hours_count":int(l.get("rem_hours_count",0)or 0),"dual_source_wu_metar_verified":C,"max_box_cost_net":.994,"max_opp_bid":.025,"hold_to_maturity":True,"p_model":1.,"leg_a_token_id":str(b_i.no_token),"leg_a_opp_token_id":str(b_i.yes_token),"leg_a_label":f"{d.city} Dead NO [{b_i.label}]","leg_a_side":"NO","leg_a_market_id":str(b_i.market_id),"leg_a_condition_id":str(b_i.condition_id),"leg_a_fee_rate":max(.0,float(Z1(b_i,"fee_rate",.0)or.0)),"leg_a_fee_exponent":max(1.,float(Z1(b_i,"fee_exponent",1.)or 1.)),"leg_a_neg_risk":bool(b_i.neg_risk),"ws_books":{str(b_i.no_token):{"bids":(s.get("bids")or[])[:10],"asks":(s.get("asks")or[])[:10]},str(b_i.yes_token):{"bids":(N.get("bids")or[])[:10],"asks":(N.get("asks")or[])[:10]}},"ws_books_ts":round(f,3)},c.d1_live_candidates_file if"d1_live_candidates_file"in c.__dict__ else D1_LIVE_CANDIDATES_FILE,LIVE_POLYMARKET_DIR/"d1_live_box_candidates.jsonl",uma_status=str(Z1(b_i,"uma_resolution_status","")or""))
        V=.995 if(e-f)<=1.2e4 else.994;aE=round(1.-V,4)
        if not T and am and C and(e-f)<=28800. and.94<=bf<=V:c.emit_live_single_leg_maker_lock_candidate(sleeve_source="W_PRUNE1_DEAD_NO_BOND",asset=f"{d.city}_{d.icao}",dedupe_key=f"W_PRUNE1_MKR_{b_i.market_id}",pair_dedupe_key=f"W_PRUNE1_{b_i.market_id}",token_id=b_i.no_token,opp_token_id=b_i.yes_token,market_id=b_i.market_id,condition_id=b_i.condition_id,side_label="NO",display_label=f"{d.city} Dead NO [{b_i.label}]",bk_win={**s,"_s2_meta":{"dual_source_wu_metar_verified":C}},bk_opp=N,neg_risk=bool(b_i.neg_risk),close_ts=float(e),now_ts=f,min_resting_bid=.94,max_resting_bid=V,min_maker_edge=aE,max_opp_bid=.025,hold_to_maturity=True,p_model=1.,event_id=str(d.event_id))
     if N and s and float(Z1(b_i,"fee_rate",.0)or.0)==.0:
      a5=scan_binary_complete_set_arb(market_id=b_i.market_id,condition_id=b_i.condition_id,yes_token=b_i.yes_token,no_token=b_i.no_token,asks_yes_raw=N.get("asks")or[],asks_no_raw=s.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["C1_BINARY_COMPLETE_SET"],fee_rate=.0,max_box_cost_net=.995)
      if a5.get("filled"):
       opps_out.append({"sleeve":"C1_BINARY_COMPLETE_SET","market":f"{d.city} ({d.icao}) Complete-Set [{b_i.label}]","ask_vwap":a5["box_cost_net"],"p_model":1.,"net_edge":a5["riskless_floor_per_pair"],"l1_usd":a5["l1_usd"],"close_ts":e});A=Z1(b_i,"neg_risk",None);a3={"token_id":b_i.yes_token,"opp_token_id":b_i.no_token,"condition_id":b_i.condition_id,"side":"YES","label":"YES","market_id":b_i.market_id,"fee_rate":.0,"fee_exponent":1.,"strike":1e2,"neg_risk":bool(A)};a2={"token_id":b_i.no_token,"opp_token_id":b_i.yes_token,"condition_id":b_i.condition_id,"side":"NO","label":"NO","market_id":b_i.market_id,"fee_rate":.0,"fee_exponent":1.,"strike":1e2,"neg_risk":bool(A)};await c.open_shadow_two_leg_box(sleeve="C1_BINARY_COMPLETE_SET",dedupe_key=f"C1_W_{b_i.market_id}",asset=f"{d.city}_{d.icao}",title=f"{d.city} YES+NO Complete Set [{b_i.label}]",leg_a=a3,leg_b=a2,bk_a=N,bk_b=s,close_ts=e,max_box_cost_net=.995,extra={"is_complete_set":True,"market_id":b_i.market_id,"condition_id":b_i.condition_id});aF=.996 if not A else.992;bg=172800. if not A else 86400.
       if A is not None and(e-f)<=bg and float(a5["box_cost_net"])<=aF:c.emit_live_two_leg_box_candidate(sleeve_source="C1_BINARY_COMPLETE_SET",box_type="COMPLETE_SET",asset=f"{d.city}_{d.icao}",dedupe_key=f"C1_W_{b_i.market_id}",leg_a=a3,leg_b=a2,bk_a=N,bk_b=s,close_ts=float(e),now_ts=f,max_box_cost_override=aF)
    bi=evaluate_weather_event_slate(d,I,g,target_budget_usd=BANKROLL_TICKETS["T1000"]["W3_WEATHER_SLATE_ARB"]);q=bi.get("full_slate_arb")
    if len(g)==len(d.buckets):ba=all(g[b.market_id].get("ask_yes",0)>0 for b in d.buckets);a9=all(g[b.market_id].get("ask_no",0)>0 for b in d.buckets);aJ=round(sum(float(g[b.market_id]["ask_yes"])for b in d.buckets),4)if ba else None;aI=round(sum(float(g[b.market_id]["ask_no"])for b in d.buckets),4)if a9 else None;a4=max(range(len(d.buckets)),key=lambda idx_b:float(I[idx_b]))if I else 0;ak=d.buckets[a4]if d.buckets else None;ae=float(g[ak.market_id].get("ask_yes")or.0)if ak else.0;c._record_market_telemetry(key=f"W_SLATE_{d.event_id}",min_interval_sec=45. if(e-f)<=7200. else 90.,now_ts=f,sig=(aJ,aI,l["running_ext_c"],round(ae,3),(q or{}).get("mode")),payload={"type":"WEATHER_SLATE","event_id":d.event_id,"city":d.city,"icao":d.icao,"metric":d.metric,"obs_date":d.obs_date.isoformat(),"n_buckets":len(d.buckets),"tte_sec":round(e-f,0),"obs_count":l["obs_count"],"latest_c":l["latest_temp_c"],"running_ext_c":l["running_ext_c"],"ens_iqr_c":l["peak_iqr_c"],"solar_lock":l["is_solar_lock"],"top_bucket":ak.label if ak else None,"top_p":round(float(I[a4]),4)if I else None,"top_ask_yes":round(ae,4)if ae>0 else None,"sum_yes_l1":aJ,"sum_no_l1":aI,"no_payout":len(d.buckets)-1,"arb_mode":(q or{}).get("mode")})
    if q:bw=float(q.get("guaranteed_payout_per_set")or 1.);opps_out.append({"sleeve":"W3_WEATHER_SLATE_ARB","market":f"{d.city} ({d.icao}) {d.obs_date} Full-Slate ({len(d.buckets)} buckets, {q.get('side','ALL_BUCKETS_YES')})","ask_vwap":round(float(q["sum_asks"])/bw,4),"p_model":1.,"net_edge":round(float(q["guaranteed_edge_per_set"])/bw,4),"l1_usd":q["total_cost_usd"]});await c.open_shadow_weather_slate(d,q,e)
    if all(b.market_id in o for b in d.buckets):await c.execute_ctf_overround_mint_sell(dedupe_key=f"CTF_OVR_W_{d.event_id}",asset=f"{d.city}_{d.icao}",title=f"{d.city} {d.obs_date} Weather NegRisk Overround Mint-Sell",legs_bids_spec=[{"bids":o[b.market_id].get("bids")or[],"fee_rate":float(Z1(b,"fee_rate",.0)or.0),"fee_exponent":1.}for b in d.buckets],close_ts=e,min_net_proceeds_per_set=1.004,opps_out=opps_out,extra={"overround_kind":"WEATHER_NEGRISK","event_id":d.event_id})
   else:o={}
   if is_shadow_sleeve_quarantined("W2_ENSEMBLE_VALUE")and is_shadow_sleeve_quarantined("W2_MAKER_OVERROUND"):continue
   k=int(l.get("ensemble_member_count")or 0);D=float(l.get("peak_iqr_c")or.0);S=f"W2_EVENT_{d.event_id}"in c.entered_keys or f"W2_EVENT_{d.event_id}"in c.inflight_keys;J=f"W2M_EVENT_{d.event_id}"in c.entered_keys or f"W2M_EVENT_{d.event_id}"in c.inflight_keys;t=None;n=None;aO=sorted(range(len(I)),key=lambda i:-I[i])[:2]
   for bx in aO:
    Q=I[bx]
    if Q<.24:continue
    b=d.buckets[bx];bo=float(Z1(b,"fee_rate",.0)or.0);bk=o.get(b.market_id)or await c.fetch_json(f"{CLOB_URL}/book?token_id={b.yes_token}",timeout=3.5)
    if not bk:continue
    ar=bk.get("asks")or[];a_=bk.get("bids")or[];W,G=extract_best_bid(a_);H=[float(a["price"])for a in ar if float(a.get("price",0))>0 and float(a.get("size",0))>0]
    if bo==.0 and H and W>0 and(min(H)-W)>=.02:
     aY=round(min(H),4);p=round(min(W+.01,aY-.01),4);u=Q-p
     if.14<=p<=.65 and u>=.055 and k>=50 and G>=10.:opps_out.append({"sleeve":"W2_MAKER_OVERROUND","market":f"{d.city} ({d.icao}) {d.obs_date} -> {b.label} [MakerBid]","ask_vwap":p,"p_model":round(Q,4),"net_edge":round(u,4),"l1_usd":G})
     if(not S and not J and(e-f)>=5400. and k>=50 and D<=2.2 and not l.get("convective_cold_pool")and G>=10. and.14<=p<=.62 and Q>=.3 and u>=.085):
      if n is None or u>n[0]:n=(u,Q,p,b,bk)
    z=walk_l2_book_asks(ar,50.,fee_rate=bo)
    if not z.get("filled"):continue
    al=z["eff_px"];av=Q-al
    if.1<=al<=.62 and av>=.04 and k>=50:opps_out.append({"sleeve":"W2_ENSEMBLE_VALUE","market":f"{d.city} ({d.icao}) {d.obs_date} -> {b.label}","ask_vwap":al,"p_model":round(Q,4),"net_edge":round(av,4),"l1_usd":z["l1_usd"]})
    if(not S and not J and k>=50 and D<=2.2 and not l.get("convective_cold_pool")and.16<=al<=.62 and Q>=.34 and av>=.095):
     if t is None or av>t[0]:t=(av,Q,al,b,bk)
   if t is not None and os.getenv("PM_DISABLE_SHADOW_W2_TAKER","0")!="1":_,a0,_,O,bl=t;await c.open_shadow_position(sleeve="W2_ENSEMBLE_VALUE",dedupe_key=f"W2_{d.event_id}_{O.market_id}",asset_or_city=f"{d.city}_{d.icao}",title=f"{d.title} [{O.label}]",side_label="YES",token_id=O.yes_token,fee_rate=float(Z1(O,"fee_rate",.0)or.0),p_model=a0,close_ts=e,extra={"event_id":d.event_id,"market_id":O.market_id,"condition_id":O.condition_id,"icao":d.icao,"obs_date":d.obs_date.isoformat(),"bucket_label":O.label,"bias_c":l["bias_c"],"ensemble_members":k,"peak_iqr_c":D},prefetched_book=bl)
   elif n is not None:_,bc,_,ao,bu=n;await c.post_shadow_maker_entry(sleeve="W2_MAKER_OVERROUND",dedupe_key=f"W2M_{d.event_id}_{ao.market_id}",asset=f"{d.city}_{d.icao}",title=f"{d.title} [{ao.label}]",side_label="YES",token_id=ao.yes_token,p_model=bc,close_ts=e,extra={"execution_mode":"POST_ONLY_WEATHER_MAKER_ZERO_FEE","event_id":d.event_id,"market_id":ao.market_id,"condition_id":ao.condition_id,"icao":d.icao,"obs_date":d.obs_date.isoformat(),"bucket_label":ao.label,"bias_c":l["bias_c"],"ensemble_members":k,"peak_iqr_c":D},prefetched_book=bu)
 async def scan_barrier_markets(c,opps_out):
  u=time.time();au=asyncio.get_running_loop();H=collections.defaultdict(list)
  for r in c.barrier_rungs.values():
   if r.end_ts>u+300:H[r.event_id].append(r)
  for T,F in H.items():
   Y=F[0];n=c.spots.get(Y.asset,.0);ag=Y.end_ts-u;e={};a=[]
   if n>0 and Y.asset in ASSET_BINANCE_SYMBOL:
    f={};ac=c.barrier_ext_cache.get(T)
    for w in sorted({int(r.start_ts//60)for r in F}):
     ck=f"{Y.asset}_{w}";i=c.barrier_ext_cache.get(ck)or ac
     if i is None or(u-i[0])>=90.:
      E=await asyncio.to_thread(fetch_binance_window_extremes_sync,Y.asset,float(w*60),u,"1m")
      if E:c.barrier_ext_cache[ck]=(u,E)
      f[w]=E
     else:f[w]=i[1]
    d=[]
    for r in F:
     if f"B4_{r.market_id}"in c.entered_keys:continue
     j=f.get(int(r.start_ts//60))
     if j is None:continue
     aj,ak=float(j[0]),float(j[1])
     if(r.direction=="UP"and aj>=r.strike*1.0005)or(r.direction=="DOWN"and ak<=r.strike*.9995):d.append((r,aj,ak))
    if d:
     ae=await c.fetch_books_batch([rt[0].yes_token for rt in d],timeout=2.5)
     for o,ao,ap in d:
      M=ae.get(o.yes_token)
      if not M:continue
      af,_=extract_best_bid(M.get("bids")or[]);Q=walk_l2_book_asks(M.get("asks")or[],1e2,fee_rate=o.fee_rate,min_l1_usd=15.,max_ask_px=.99)
      if Q.get("filled")and af>=.78 and.85<=float(Q["eff_px"])<=.984:opps_out.append({"sleeve":"B4_TOUCHED_BARRIER_WICK_LOCK","market":f"{o.asset} Breached 1m Wick Lock: {o.question}","ask_vwap":Q["eff_px"],"p_model":1.,"net_edge":round(1.-float(Q["eff_px"]),4),"l1_usd":Q["l1_usd"]});await c.open_shadow_position(sleeve="B4_TOUCHED_BARRIER_WICK_LOCK",dedupe_key=f"B4_{o.market_id}",asset_or_city=o.asset,title=o.question,side_label="YES",token_id=o.yes_token,fee_rate=o.fee_rate,p_model=1.,close_ts=o.end_ts,extra={"market_id":o.market_id,"condition_id":o.condition_id,"strike":o.strike,"direction":o.direction,"fin_high":ao,"fin_low":ap},prefetched_book=M)
    g=[]
    for r in F:
     if abs(math.log(r.strike/n))>.14:continue
     j=f.get(int(r.start_ts//60));aq=max(n,j[0])if j else n;ar=min(n,j[1])if j else n
     if(r.direction=="UP"and aq>=r.strike)or(r.direction=="DOWN"and ar<=r.strike):continue
     g.append(r)
    e=(await c.fetch_books_batch([r.yes_token for r in g]+[r.no_token for r in g],timeout=3.)if g and ag<=3*86400 else{})
    for r in g:
     U=r.end_ts-u;y=e.get(r.yes_token);x=e.get(r.no_token)
     if Z1(c,"riskless_bridge_only",False)and not c.single_scan and U>1500.:continue
     al,at=get_wing_implied_vol(r.asset,n,r.strike,U);h=first_passage_touch_prob(n,r.strike,U,al,r.direction,wick_vol_multiplier=c.barrier_wick_mult)
     if(c.single_scan or not is_shadow_sleeve_quarantined("B1_CONVEX_TAIL_YES"))and 7200<=U<=10*86400 and.07<=h<=.48:
      ai=y or await c.fetch_json(f"{CLOB_URL}/book?token_id={r.yes_token}",timeout=3.)
      if ai:
       R=walk_l2_book_asks(ai.get("asks")or[],25.,fee_rate=CRYPTO_FEE_RATE)
       if R.get("filled")and.04<=R["vwap"]<=.32:
        L=h-R["eff_px"]
        if L>=.03:opps_out.append({"sleeve":"B1_CONVEX_TAIL_YES","market":f"{r.asset} {r.question}","ask_vwap":R["eff_px"],"p_model":round(h,4),"net_edge":round(L,4),"l1_usd":R["l1_usd"]})
        if L>=.12 and(h/R["eff_px"])>=1.75 and R["vwap"]<=.2:logger.info(f"[TELEMETRY_ONLY:B1_EXTREME_DISLOCATION] {r.asset} {r.question} ask={R['eff_px']:.3f} p={h:.3f}")
     v=1.-h
     if not c.single_scan and 60.<=U<=1200. and v>=.9992:
      C=x or await c.fetch_json(f"{CLOB_URL}/book?token_id={r.no_token}",timeout=3.);m=y or await c.fetch_json(f"{CLOB_URL}/book?token_id={r.yes_token}",timeout=3.)
      if C and m:
       l={**C,"_s2_meta":{"rem_sec":round(U,2),"leg_a_market_fee_rate":float(r.fee_rate),"leg_a_fee_exponent":float(r.fee_exponent)}};N=bool(c.emit_live_single_leg_lock_candidate(sleeve_source="B2_BARRIER_NO_LOCK",asset=r.asset,dedupe_key=f"B2LIVE_{r.market_id}",token_id=r.no_token,opp_token_id=r.yes_token,market_id=r.market_id,condition_id=r.condition_id,side_label="NO",display_label=f"{r.asset} Barrier NO Lock: {r.question[:44]}",bk_win=l,bk_opp=m,fee_rate=r.fee_rate,fee_exponent=r.fee_exponent,neg_risk=False,close_ts=r.end_ts,now_ts=u,max_lock_eff_px=min(.993,round(v-.004,4)),max_opp_bid=.02,hold_to_maturity=True,p_model=v))
       if not N:
        k,_=extract_best_bid(C.get("bids")or[]);S,_=extract_best_bid(m.get("bids")or[])
        if.94<=k<=.992 and S<=.02:Z=round(.2*float(r.fee_rate)*((k*(1.-k))**float(r.fee_exponent)),5)if float(r.fee_rate)>.0 else.0;c.emit_live_single_leg_maker_lock_candidate(sleeve_source="B2_BARRIER_NO_LOCK",asset=r.asset,dedupe_key=f"B2LIVE_MKR_{r.market_id}",pair_dedupe_key=f"B2LIVE_{r.market_id}",token_id=r.no_token,opp_token_id=r.yes_token,market_id=r.market_id,condition_id=r.condition_id,side_label="NO",display_label=f"{r.asset} Barrier NO Maker Lock: {r.question[:40]}",bk_win=l,bk_opp=m,neg_risk=False,close_ts=r.end_ts,now_ts=u,min_resting_bid=.94,max_resting_bid=.992,min_maker_edge=.006,max_opp_bid=.02,hold_to_maturity=True,p_model=v,maker_rebate_ps=Z)
     if 3600<=U<=36000 and v>=.88:
      ad=x or await c.fetch_json(f"{CLOB_URL}/book?token_id={r.no_token}",timeout=3.)
      if ad:
       X=walk_l2_book_asks(ad.get("asks")or[],1e2,fee_rate=CRYPTO_FEE_RATE)
       if X.get("filled")and.65<=X["vwap"]<=.91:
        K=v-X["eff_px"];O=evaluate_barrier_no_net_ev(h,X["vwap"],fee_rate=CRYPTO_FEE_RATE)
        if K>=.025:opps_out.append({"sleeve":"B2_BARRIER_NO_LOCK","market":f"{r.asset} NO: {r.question}","ask_vwap":X["eff_px"],"p_model":round(v,4),"net_edge":round(K,4),"l1_usd":X["l1_usd"]})
        if K>=.038 and O["eligible"]:await c.open_shadow_position(sleeve="B2_BARRIER_NO_LOCK",dedupe_key=f"B2_{r.market_id}",asset_or_city=r.asset,title=r.question,side_label="NO",token_id=r.no_token,fee_rate=CRYPTO_FEE_RATE,p_model=v,close_ts=r.end_ts,extra={"market_id":r.market_id,"condition_id":r.condition_id,"start_ts":r.start_ts,"strike":r.strike,"direction":r.direction,"iv_wing":round(al,4),"loss_to_gain_ratio":O["loss_to_gain_ratio"]},prefetched_book=ad)
   s=[r for r in F if 60.<(r.end_ts-u)<=32*86400.]
   if len(s)>=2:
    z=[t for r in s for t in(r.yes_token,r.no_token)if t not in e]
    if z:e.update(await c.fetch_books_batch(z,timeout=3.))
    for r in s:
     D,B=e.get(r.yes_token),e.get(r.no_token)
     if not D or not B:continue
     an=walk_l2_book_asks(D.get("asks")or[],40.,fee_rate=r.fee_rate,min_l1_usd=.05,fee_exponent=r.fee_exponent);am=walk_l2_book_asks(B.get("asks")or[],40.,fee_rate=r.fee_rate,min_l1_usd=1.,fee_exponent=r.fee_exponent);a.append({"strike":r.strike,"direction":r.direction,"market_id":r.market_id,"condition_id":r.condition_id,"yes_token":r.yes_token,"no_token":r.no_token,"fee_rate":r.fee_rate,"fee_exponent":r.fee_exponent,"neg_risk":r.neg_risk,"ask_yes":an.get("vwap")if an.get("filled")else None,"ask_no":am.get("vwap")if am.get("filled")else None,"bk_yes":D,"bk_no":B,"start_ts":r.start_ts,"end_ts":r.end_ts,"uma_resolution_status":r.uma_resolution_status,"neg_risk_augmented":r.neg_risk_augmented,"is_other_outcome":r.is_other_outcome,"is_placeholder_outcome":r.is_placeholder_outcome,"neg_risk_market_id":r.neg_risk_market_id,"event_id":r.event_id,"cancel_rule_tag":r.cancel_rule_tag,"asset":r.asset,"tz_tag":Z1(r,"tz_tag","UNSPECIFIED"),"oracle_feed":Z1(r,"oracle_feed",""),"desc_rule_sig":Z1(r,"desc_rule_sig","")})
   if len(a)>=2:
    A=detect_barrier_monotonicity_boxes(a,fee_rate=Y.fee_rate,max_box_cost_net=1.2,require_identity=True)
    if A:G=A[0];c._record_market_telemetry(key=f"B3_DIAG_{T}",min_interval_sec=60.,now_ts=u,sig=(G["direction"],G["low_strike"],G["high_strike"],G["box_cost_gross"],G["box_cost_net"]),payload={"type":"BARRIER_MONO_BEST","asset":Y.asset,"event_id":T,"spot":n,"direction":G["direction"],"low_strike":G["low_strike"],"high_strike":G["high_strike"],"gross_box_l1":G["box_cost_gross"],"net_box_l1":G["box_cost_net"]})
    aa=[b for b in A if float(b["box_cost_net"])<=.995];W={str(q["yes_token"]):q for q in a};ab={str(q["no_token"]):q for q in a}
    for p in aa:
     V=W.get(p["yes_token"]);qn=ab.get(p["no_token"])
     if not V or not qn:continue
     P=walk_equal_shares_dominance_box(V["bk_yes"].get("asks")or[],qn["bk_no"].get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["B3_BARRIER_MONO_BOX"],fee_rate_a=float(V["fee_rate"]),fee_rate_b=float(qn["fee_rate"]),fee_exponent_a=float(V.get("fee_exponent",1.)),fee_exponent_b=float(qn.get("fee_exponent",1.)),max_box_cost_net=.995,min_shares=6,min_box_notional_usd=1.)
     if P.get("filled"):
      opps_out.append({"sleeve":"B3_BARRIER_MONO_BOX","market":f"{Y.asset} Barrier Box {p['label']}","ask_vwap":round(float(P["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(P["box_cost_net"]),4),"l1_usd":P["l1_usd"],"close_ts":V["end_ts"]});I={"token_id":p["yes_token"],"opp_token_id":p["yes_opp_token"],"condition_id":p["leg_yes_condition_id"],"side":"YES","label":f"YES_{p['direction']}","market_id":p["leg_yes_market_id"],"fee_rate":float(V["fee_rate"]),"fee_exponent":float(V.get("fee_exponent",1.)),"neg_risk":bool(V.get("neg_risk",False)),"strike":float(p["low_strike"]if p["direction"]=="UP"else p["high_strike"])};J={"token_id":p["no_token"],"opp_token_id":p["no_opp_token"],"condition_id":p["leg_no_condition_id"],"side":"NO","label":f"NO_{p['direction']}","market_id":p["leg_no_market_id"],"fee_rate":float(qn["fee_rate"]),"fee_exponent":float(qn.get("fee_exponent",1.)),"neg_risk":bool(qn.get("neg_risk",False)),"strike":float(p["high_strike"]if p["direction"]=="UP"else p["low_strike"])};await c.open_shadow_two_leg_box(sleeve="B3_BARRIER_MONO_BOX",dedupe_key=f"B3_{Y.asset}_{p['leg_yes_market_id']}_{p['leg_no_market_id']}",asset=Y.asset,title=f"{Y.asset} Barrier Box {p['label']}",leg_a=I,leg_b=J,bk_a=V["bk_yes"],bk_b=qn["bk_no"],close_ts=float(V["end_ts"]),max_box_cost_net=.995,extra={"is_barrier_mono_box":True,"direction":p["direction"],"low_strike":p["low_strike"],"high_strike":p["high_strike"]})
      if((float(V["end_ts"])-u)<=604800. and float(P["box_cost_net"])<=.99 and c._can_emit_zero_loss_math_live("B3_BARRIER_MONO_BOX",float(V["end_ts"]),u,p_model=1.)):c.emit_live_two_leg_box_candidate(sleeve_source="B3_BARRIER_MONO_BOX",box_type="BARRIER_MONO",asset=Y.asset,dedupe_key=f"B3_{Y.asset}_{p['leg_yes_market_id']}_{p['leg_no_market_id']}",leg_a=I,leg_b=J,bk_a=V["bk_yes"],bk_b=qn["bk_no"],close_ts=float(V["end_ts"]),now_ts=u,k_low=float(p["low_strike"]),k_high=float(p["high_strike"]))
 async def scan_multistrike_markets(d,opps_out):
  J=time.time()
  for v,u in list(d.strike_ladders.items()):
   await asyncio.sleep(0)
   if not u:continue
   c=u[0].asset;H=d.spots.get(c,.0)
   if H<=0:continue
   S=u[0].end_ts-J
   if S<=900:continue
   p=d.get_return_bps(c,60.);R=[r for r in u if abs(math.log(r.strike/H))<=.08]
   if not R:continue
   i=(bool(Z1(d,"riskless_bridge_only",False))or(not d.single_scan and is_shadow_sleeve_quarantined("M1_SVI_MAKER_SCALP")and is_shadow_sleeve_quarantined("M2_STRIKE_CONVERGENCE")));A=({}if i else evaluate_coherent_strike_ladder(c,H,R,S,now_ts=J).get("by_market_id",{}));a=[];g=({}if("fetch_json"in d.__dict__ and"fetch_books_batch"not in d.__dict__)else await d.fetch_books_batch([t for sr_x in R for t in(sr_x.yes_token,sr_x.no_token)if t],timeout=3.))
   for e in R:
    h=(None if i else(A.get(e.market_id)or evaluate_svi_digital_fair_value(c,H,e.strike,S,is_downward=e.is_downward,now_ts=J)))
    if g:m,l=g.get(e.yes_token),g.get(e.no_token)
    else:m,l=await asyncio.gather(d.fetch_json(f"{CLOB_URL}/book?token_id={e.yes_token}",timeout=3.),d.fetch_json(f"{CLOB_URL}/book?token_id={e.no_token}",timeout=3.))
    if not m or not l:continue
    if d._unchanged_tob_skip(f"MS_C1_{e.market_id}",m,l,J,ttl_sec=12.):continue
    s=scan_binary_complete_set_arb(market_id=e.market_id,condition_id=e.condition_id,yes_token=e.yes_token,no_token=e.no_token,asks_yes_raw=m.get("asks")or[],asks_no_raw=l.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["C1_BINARY_COMPLETE_SET"],fee_rate=CRYPTO_FEE_RATE)
    if s.get("filled"):
     opps_out.append({"sleeve":"C1_BINARY_COMPLETE_SET","market":f"{c} Complete-Set {e.question}","ask_vwap":s["box_cost_net"],"p_model":1.,"net_edge":s["riskless_floor_per_pair"],"l1_usd":s["l1_usd"],"close_ts":e.end_ts});C={"token_id":e.yes_token,"opp_token_id":e.no_token,"condition_id":e.condition_id,"side":"YES","label":"YES","market_id":e.market_id,"fee_rate":CRYPTO_FEE_RATE,"strike":float(e.strike)};E={"token_id":e.no_token,"opp_token_id":e.yes_token,"condition_id":e.condition_id,"side":"NO","label":"NO","market_id":e.market_id,"fee_rate":CRYPTO_FEE_RATE,"strike":float(e.strike)};await d.open_shadow_two_leg_box(sleeve="C1_BINARY_COMPLETE_SET",dedupe_key=f"C1_{e.market_id}",asset=c,title=f"{c} YES+NO Complete Set: {e.question}",leg_a=C,leg_b=E,bk_a=m,bk_b=l,close_ts=e.end_ts,max_box_cost_net=.994,extra={"is_complete_set":True,"market_id":e.market_id,"condition_id":e.condition_id})
     if(e.end_ts-J)<=86400. and float(s["box_cost_net"])<=.988:d.emit_live_two_leg_box_candidate(sleeve_source="C1_BINARY_COMPLETE_SET",box_type="COMPLETE_SET",asset=c,dedupe_key=f"C1_{e.market_id}",leg_a=C,leg_b=E,bk_a=m,bk_b=l,close_ts=float(e.end_ts),now_ts=J,k_low=float(e.strike),k_high=float(e.strike))
    Y=walk_l2_book_asks(m.get("asks")or[],1e2,fee_rate=CRYPTO_FEE_RATE);X=walk_l2_book_asks(l.get("asks")or[],1e2,fee_rate=CRYPTO_FEE_RATE);a.append({"strike":e.strike,"is_downward":e.is_downward,"market_id":e.market_id,"condition_id":e.condition_id,"yes_token":e.yes_token,"no_token":e.no_token,"ask_yes":Y.get("vwap")if Y.get("filled")else None,"ask_no":X.get("vwap")if X.get("filled")else None,"asks_yes":m.get("asks")or[],"asks_no":l.get("asks")or[],"bk_yes":m,"bk_no":l,"end_ts":e.end_ts})
    for f,Z,k,j,K in([]if(h is None or(is_shadow_sleeve_quarantined("M1_SVI_MAKER_SCALP")and is_shadow_sleeve_quarantined("M2_STRIKE_CONVERGENCE")))else[("YES",e.yes_token,Y,h["p_yes"],m),("NO",e.no_token,X,h["p_no"],l)]):
     if not k.get("filled"):continue
     I=k["eff_px"];T=j-I;L=(f=="YES"and not e.is_downward)or(f=="NO"and e.is_downward)
     if(L and p<-12.)or((not L)and p>12.):continue
     if.14<=I<=.9 and T>=.025:opps_out.append({"sleeve":"M1_OR_M2_STRIKE_SVI","market":f"{c} {e.question} ({f})","ask_vwap":I,"p_model":j,"net_edge":round(T,4),"l1_usd":k["l1_usd"]})
     w=j-(float(k["best_ask"])-.01)
     if 10800<=S<=86400 and.19<=k["best_ask"]<=.81 and w>=.06:await d.post_shadow_maker_entry(sleeve="M1_SVI_MAKER_SCALP",dedupe_key=f"M1_{e.market_id}_{f}",asset=c,title=e.question,side_label=f,token_id=Z,p_model=j,close_ts=e.end_ts,extra={"execution_mode":"POST_ONLY_MAKER_ZERO_FEE","market_id":e.market_id,"condition_id":e.condition_id,"strike":e.strike,"is_downward":e.is_downward,"iv_annual":h["iv_annual"],"z_sigma":h["z_sigma"]},prefetched_book=K)
     if(1200<=S<=6300 and.68<=k["vwap"]<=.9 and h["z_sigma"]>=1.75 and j>=.93 and T>=.045):await d.open_shadow_position(sleeve="M2_STRIKE_CONVERGENCE",dedupe_key=f"M2_{e.market_id}_{f}",asset_or_city=c,title=e.question,side_label=f,token_id=Z,fee_rate=CRYPTO_FEE_RATE,p_model=j,close_ts=e.end_ts,extra={"market_id":e.market_id,"condition_id":e.condition_id,"strike":e.strike,"is_downward":e.is_downward,"iv_annual":h["iv_annual"],"z_sigma":h["z_sigma"]},prefetched_book=K)
   if len(a)>=2:
    N=sorted([q for q in a if not q.get("is_downward")],key=lambda x:x["strike"]);b=None
    for V in range(len(N)-1):
     P,M=float(N[V].get("ask_yes")or 1.),float(N[V+1].get("ask_no")or 1.)
     if 0<P<1. and 0<M<1.:
      W=P+M+CRYPTO_FEE_RATE*(P*(1.-P)+M*(1.-M))
      if b is None or W<b[0]:b=(round(W,4),round(P+M,4),float(N[V]["strike"]),float(N[V+1]["strike"]))
    if b is not None:d._record_market_telemetry(key=f"M3_DIAG_{v}",min_interval_sec=60.,now_ts=J,sig=b,payload={"type":"LADDER_MONO_BEST","asset":c,"ladder_key":v,"spot":H,"tte_sec":round(S,0),"low_strike":b[2],"high_strike":b[3],"gross_box_l1":b[1],"net_box_l1":b[0]})
   Q=detect_ladder_monotonicity_boxes(a,fee_rate=CRYPTO_FEE_RATE);z={str(q["yes_token"]):q for q in a};B={str(q["no_token"]):q for q in a}
   for y in Q:
    n=z.get(str(y.get("yes_token_low")or""));G=B.get(str(y.get("no_token_high")or""))
    if not n or not G:continue
    O=walk_equal_shares_dominance_box(n.get("asks_yes")or[],G.get("asks_no")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["M3_LADDER_MONO_BOX"],fee_rate_a=CRYPTO_FEE_RATE,fee_rate_b=CRYPTO_FEE_RATE,max_box_cost_net=.996,min_shares=10,min_box_notional_usd=9.)
    if O.get("filled"):
     opps_out.append({"sleeve":"M3_LADDER_MONO_BOX","market":f"{c} Box YES>{y['low_strike']} + NO>{y['high_strike']}","ask_vwap":round(float(O["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(O["box_cost_net"]),4),"l1_usd":O["l1_usd"],"close_ts":n["end_ts"]});D={"token_id":y["yes_token_low"],"opp_token_id":str(n["no_token"]),"condition_id":str(n.get("condition_id")or""),"side":"YES","label":f"YES>{y['low_strike']}","market_id":y["low_market_id"],"fee_rate":CRYPTO_FEE_RATE,"strike":float(y["low_strike"])};F={"token_id":y["no_token_high"],"opp_token_id":str(G["yes_token"]),"condition_id":str(G.get("condition_id")or""),"side":"NO","label":f"NO>{y['high_strike']}","market_id":y["high_market_id"],"fee_rate":CRYPTO_FEE_RATE,"strike":float(y["high_strike"])};await d.open_shadow_two_leg_box(sleeve="M3_LADDER_MONO_BOX",dedupe_key=f"M3_{c}_{y['low_market_id']}_{y['high_market_id']}",asset=c,title=f"{c} Ladder Box YES>{y['low_strike']} + NO>{y['high_strike']}",leg_a=D,leg_b=F,bk_a=n["bk_yes"],bk_b=G["bk_no"],close_ts=float(n["end_ts"]),max_box_cost_net=.996,extra={"is_mono_box":True,"low_strike":y["low_strike"],"high_strike":y["high_strike"],"low_market_id":y["low_market_id"],"high_market_id":y["high_market_id"]})
     if(float(n["end_ts"])-J)<=86400. and float(O["box_cost_net"])<=.988:d.emit_live_two_leg_box_candidate(sleeve_source="M3_LADDER_MONO_BOX",box_type="LADDER_MONO",asset=c,dedupe_key=f"M3_{c}_{y['low_market_id']}_{y['high_market_id']}",leg_a=D,leg_b=F,bk_a=n["bk_yes"],bk_b=G["bk_no"],close_ts=float(n["end_ts"]),now_ts=J,k_low=float(y["low_strike"]),k_high=float(y["high_strike"]))
   U=f"{c}_{int(u[0].end_ts)}";o=d.negrisk_ladders.get(U)or[]
   if o:await d._scan_negrisk_bundles_for_ladder(asset=c,spot=H,rungs=u,nr_brackets=o,ms_book_cache={**{str(q["yes_token"]):q["bk_yes"]for q in a},**{str(q["no_token"]):q["bk_no"]for q in a}},opps_out=opps_out)
 async def _scan_negrisk_bundles_for_ladder(j,asset,spot,rungs,nr_brackets,ms_book_cache,opps_out):
  g=build_negrisk_cross_box_bundles(rungs,nr_brackets,spot=spot,max_strike_dist_log=.1,tail_max_strike_dist_log=.22)
  if not g:return
  b=dict(ms_book_cache);e=sorted({str(lg["token_id"])for bnd in g for lg in bnd["legs"]if str(lg["token_id"])not in b})
  if e:b.update(await j.fetch_books_batch(e,timeout=3.))
  a=None
  for bnd in g:
   c=bnd["legs"]
   if not all(str(lg["token_id"])in b for lg in c):continue
   p=float(bnd["guaranteed_payout"]);h=round(p*.992,4);k=[{"asks":b[str(lg["token_id"])].get("asks")or[],"fee_rate":float(lg.get("fee_rate",CRYPTO_FEE_RATE)),"fee_exponent":1.}for lg in c];q=sum(r+float(lg.get("fee_rate",CRYPTO_FEE_RATE))*r*(1.-r)for lg in c for r in[j._best_ask_sz(b[str(lg["token_id"])])[0]]);f=round(q/max(1.,p),4)
   if f<=1.15 and(a is None or f<a[0]):a=(f,str(bnd["label"]),p,float(bnd["end_ts"]))
   o=walk_equal_shares_multi_leg_box(k,target_budget_usd=BANKROLL_TICKETS["T1000"]["N1_NEGRISK_CROSS_BOX"],guaranteed_payout_per_bundle=p,max_bundle_cost_net=round(p*1.005,4),min_shares=6,min_box_notional_usd=5.5)
   if not o.get("filled"):continue
   d=float(o["box_cost_net"]);i=round(p-d,4);opps_out.append({"sleeve":"N1_NEGRISK_CROSS_BOX","market":f"{asset} {bnd['label']}","ask_vwap":round(d/p,4),"p_model":1.,"net_edge":round(i/p,4),"l1_usd":o["l1_usd"],"close_ts":bnd["end_ts"]})
   if d<=h:
    await j.open_shadow_multi_leg_bundle(sleeve="N1_NEGRISK_CROSS_BOX",dedupe_key=f"N1_{asset}_{bnd['bundle_id']}",asset=asset,title=f"{asset} NegRisk Cross-Box: {bnd['label']}",legs=c,books_by_token=b,close_ts=float(bnd["end_ts"]),guaranteed_payout=p,max_bundle_cost_net=h,extra={"is_multi_leg_bundle":True,"bundle_id":bnd["bundle_id"],"guaranteed_payout":p,"legs":c});l=time.time()
    if len(c)==2 and p==1. and d<=.988 and(float(bnd["end_ts"])-l)<=172800.:m=float(c[0].get("strike")or spot or 1e2);j.emit_live_two_leg_box_candidate(sleeve_source="N1_NEGRISK_CROSS_BOX",box_type="NEGRISK_2LEG",asset=asset,dedupe_key=f"N1_{asset}_{bnd['bundle_id']}",leg_a=c[0],leg_b=c[1],bk_a=b[str(c[0]["token_id"])],bk_b=b[str(c[1]["token_id"])],close_ts=float(bnd["end_ts"]),now_ts=l,k_low=m,k_high=m)
  if a is not None:n=time.time();j._record_market_telemetry(key=f"N1_BEST_{asset}_{int(a[3])}",min_interval_sec=90.,now_ts=n,sig=(a[0],a[1]),payload={"type":"NEGRISK_CRYPTO_CROSS_BEST","asset":asset,"spot":round(spot,4),"tte_sec":round(a[3]-n,0),"payout":a[2],"net_bundle_ratio_l1":a[0],"label":a[1]})
 async def open_shadow_multi_leg_bundle(e,sleeve,dedupe_key,asset,title,legs,books_by_token,close_ts,guaranteed_payout,max_bundle_cost_net,extra):
  j=e._try_acquire_keys(dedupe_key)
  if not j:return False
  try:
   f=[{"asks":books_by_token[str(lg["token_id"])].get("asks")or[],"fee_rate":float(lg.get("fee_rate",CRYPTO_FEE_RATE)),"fee_exponent":float(lg.get("fee_exponent",1.))}for lg in legs];d=sum(extract_best_bid(books_by_token[str(lg["token_id"])].get("bids")or[])[0]for lg in legs);a={}
   for b,i in BANKROLL_TICKETS.items():
    m=walk_equal_shares_multi_leg_box(f,target_budget_usd=i[sleeve],guaranteed_payout_per_bundle=guaranteed_payout,max_bundle_cost_net=max_bundle_cost_net,min_shares=6 if b=="T100"else 8,min_box_notional_usd=7. if b=="T100"else 9.)
    if m.get("filled"):a[b]=m
   if"T1000"not in a:return False
   c=a["T1000"];k=time.time();g=f"{sleeve}_{int(k)}_{dedupe_key[-10:]}";l={"position_id":g,"dedupe_key":dedupe_key,"sleeve":sleeve,"asset_or_city":asset,"title":title,"side":"+".join(str(lg.get("label",lg.get("side","YES")))for lg in legs),"token_id":"|".join(str(lg["token_id"])for lg in legs),"fee_rate":max((float(lg.get("fee_rate",CRYPTO_FEE_RATE))for lg in legs),default=CRYPTO_FEE_RATE),"entry_ts":k,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":close_ts,"p_model_entry":round(guaranteed_payout,4),"entry_eff_px_t1000":c["eff_px"],"entry_vwap_t1000":c["vwap"],"realized_edge_t1000":c["riskless_floor_per_pair"],"entry_best_bid":round(d,4),"last_bid":round(d,4),"maker_tp_px":None,"tier_fills":a,"extra":{**extra,"legs":legs},"status":"OPEN"};e.open_positions[g]=l
   for h in j:e.entered_keys.add(h)
   e._append_ledger({"event":"SHADOW_ENTRY",**l});logger.info(f"[ENTRY:{sleeve}] {title} | {c['shares']} bundles @ net=${c['eff_px']:.4f} (guaranteed=${guaranteed_payout:.2f}, floor=${c['riskless_floor_per_pair']:+.4f}/bundle)");return True
  finally:e._release_inflight_keys(j)
 async def execute_ctf_overround_mint_sell(d,dedupe_key,asset,title,legs_bids_spec,close_ts,min_net_proceeds_per_set,opps_out,extra):
  if is_shadow_sleeve_quarantined("CTF_OVERROUND_MINT_SELL"):return False
  a=walk_equal_shares_overround_bids(legs_bids_spec,target_mint_budget_usd=BANKROLL_TICKETS["T1000"]["CTF_OVERROUND_MINT_SELL"],min_net_proceeds_per_set=min_net_proceeds_per_set,min_shares=8.)
  if not a.get("filled"):return False
  opps_out.append({"sleeve":"CTF_OVERROUND_MINT_SELL","market":title,"ask_vwap":round(2.-float(a["net_proceeds_per_set"]),4),"p_model":1.,"net_edge":a["net_edge_per_set"],"l1_usd":a["l1_usd"],"close_ts":close_ts});j=d._try_acquire_keys(dedupe_key)
  if not j:return False
  try:
   c={};b={}
   for e,i in BANKROLL_TICKETS.items():
    m=walk_equal_shares_overround_bids(legs_bids_spec,target_mint_budget_usd=i["CTF_OVERROUND_MINT_SELL"],min_net_proceeds_per_set=min_net_proceeds_per_set,min_shares=5. if e=="T100"else 8.)
    if m.get("filled"):f=float(m["shares"]);c[e]={"filled":True,"vwap":1.,"eff_px":1.,"spent_usd":round(f,2),"fee_usd":m["fee_usd"],"shares":f,"l1_usd":m["l1_usd"]};b[e]=round(f*float(m["net_edge_per_set"]),2)
   if"T1000"not in c:return False
   k=time.time();g=f"CTF_OVERROUND_MINT_SELL_{int(k)}_{dedupe_key[-10:]}";l={"position_id":g,"dedupe_key":dedupe_key,"sleeve":"CTF_OVERROUND_MINT_SELL","asset_or_city":asset,"title":title,"side":f"MINT_SELL_{len(legs_bids_spec)}L","token_id":dedupe_key,"fee_rate":.0,"entry_ts":k,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":close_ts,"closed_ts":k,"closed_utc":datetime.now(timezone.utc).isoformat(),"p_model_entry":round(float(a["net_proceeds_per_set"]),4),"entry_eff_px_t1000":1.,"entry_vwap_t1000":1.,"realized_edge_t1000":a["net_edge_per_set"],"net_payout_per_share":a["gross_proceeds_per_set"],"tier_fills":c,"tier_pnls_usd":b,"legging_adjusted_tier_pnls_usd":b,"won":b.get("T1000",.0)>0,"extra":{**extra,"n_legs":len(legs_bids_spec)},"status":"INSTANT_MINT_AND_SELL_FILLED"}
   for h in j:d.entered_keys.add(h)
   d._append_ledger({"event":"SHADOW_ENTRY",**l});d.closed_positions.append(l);d._append_ledger({"event":"SHADOW_CLOSE",**l});logger.info(f"[INSTANT_ARB:CTF_OVERROUND_MINT_SELL] {title} | net_proceeds=${a['net_proceeds_per_set']:.4f} (+{a['net_edge_per_set']:.4f}/set) | PnL T1000=${b.get('T1000',.0):+.2f}");return True
  finally:d._release_inflight_keys(j)
 async def _nr_eval_books(self,spec,books_by_token):c=[b["no_token"]for b in spec.brackets]+[b["yes_token"]for b in spec.brackets];a=await self.fetch_books_batch(c,timeout=3.);return a if all(t in a for t in c)else books_by_token
 @staticmethod
 def _nr_fill_rec(hit_t):b=float(hit_t["shares"]);a=float(hit_t["no_cost_per_share"]);return{"filled":True,"vwap":a,"eff_px":a,"spent_usd":round(b*a,2),"fee_usd":float(hit_t.get("total_fee_usd",.0)),"shares":b,"l1_usd":hit_t["l1_usd"]}
 def _acquire_instant_arb_probe(a,sleeve,market_label,ask_vwap,arb_probe,close_ts,dedupe_key,opps_out):
  opps_out.append({"sleeve":sleeve,"market":market_label,"ask_vwap":ask_vwap,"p_model":1.,"net_edge":arb_probe["net_edge_per_share"],"l1_usd":arb_probe["l1_usd"],"close_ts":close_ts})
  if float(a._instant_arb_cooldown_until.get(dedupe_key,.0)or.0)>time.time():return None
  return a._try_acquire_keys(dedupe_key)
 async def execute_negrisk_convert_positions_arb(e,spec,arb_probe,books_by_token,opps_out):
  if is_shadow_sleeve_quarantined("NR_CONV_NO_BASKET_ARB")or not spec.is_closed_convert_safe:return False
  f=int(arb_probe["m_no_legs"]);n="_".join(str(i)for i in arb_probe["question_indices"]);b=f"NRCONV_M{f}_{spec.event_id}_{n}";t=e._acquire_instant_arb_probe("NR_CONV_NO_BASKET_ARB",f"{spec.title} [convertPositions {f}/{spec.total_market_count} NO -> {f-1} USDC + YES bids]",round(1.-float(arb_probe["net_edge_per_share"]),4),arb_probe,spec.end_ts,b,opps_out)
  if not t:return False
  try:
   k=await e._nr_eval_books(spec,books_by_token);g={};d={};a=None
   for h,s in BANKROLL_TICKETS.items():
    m=detect_negrisk_convert_positions_arbs(spec,k,target_budget_usd=s["NR_CONV_NO_BASKET_ARB"],min_net_edge_per_share=.005,min_shares=5 if h=="T100"else 8);j=next((c for c in m if c["question_indices"]==arb_probe["question_indices"]),None)
    if j is not None:
     g[h]=e._nr_fill_rec(j);d[h]=round(float(j["shares"])*float(j["net_edge_per_share"]),2)
     if h=="T1000":a=j
   if a is None:return False
   o=time.time();p=f"NR_CONV_NO_BASKET_ARB_{int(o)}_{b[-10:]}";l=round(float(a["net_proceeds_per_share"]),4);q={"position_id":p,"dedupe_key":b,"sleeve":"NR_CONV_NO_BASKET_ARB","asset_or_city":"NEGRISK","title":f"{spec.title} [convertPositions m={f}/{spec.total_market_count}]","side":f"CONVERT_{f}NO","token_id":"|".join(str(x["bracket"]["no_token"])for x in a["no_legs"]),"fee_rate":.0,"entry_ts":o,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":spec.end_ts,"closed_ts":o,"closed_utc":datetime.now(timezone.utc).isoformat(),"p_model_entry":l,"entry_eff_px_t1000":a["no_cost_per_share"],"entry_vwap_t1000":a["no_cost_per_share"],"realized_edge_t1000":a["net_edge_per_share"],"net_payout_per_share":l,"tier_fills":g,"tier_pnls_usd":d,"legging_adjusted_tier_pnls_usd":d,"won":d.get("T1000",.0)>0,"extra":{"mode":"NR_CONVERT_POSITIONS","neg_risk_market_id":spec.neg_risk_market_id,"index_set_int":a["index_set"],"no_question_indices":a["question_indices"],"m_no_legs":f,"n_total":spec.total_market_count},"status":"INSTANT_CONVERT_AND_SELL_FILLED"}
   if e.single_scan and not Z1(e,"_enable_multiclip_instant_arb",False):
    for r in t:e.entered_keys.add(r)
   else:e._instant_arb_cooldown_until[b]=o+3.
   e.emit_live_negrisk_convert_candidate(sleeve_source="NR_CONV_NO_BASKET_ARB",spec=spec,dedupe_key=b,arb_hit=a,books_by_token=k,now_ts=o,fee_bips=0);e._append_ledger({"event":"SHADOW_ENTRY",**q});e.closed_positions.append(q);e._append_ledger({"event":"SHADOW_CLOSE",**q});logger.info(f"[INSTANT_ARB:NR_CONV_NO_BASKET_ARB] {q['title']} | edge=+{a['net_edge_per_set']:.4f}/set | PnL T1000=${d.get('T1000',.0):+.2f}");return True
  finally:e._release_inflight_keys(t)
 async def execute_nr2_subset_convert_arb(self,spec,arb_probe,books_by_token,opps_out):from src.polymarket_research.riskless_protocol_v2_expansion import execute_nr2_subset_convert_arb_impl as a;return await a(self,spec,arb_probe,books_by_token,opps_out,is_quarantined_fn=is_shadow_sleeve_quarantined,verify_slate_fn=verify_negrisk_adapter_slate_sync,detect_fn=detect_nr2_convert_no_subset_arbs,bankroll_tickets=BANKROLL_TICKETS,logger_obj=logger)
 scan_daily_updown_locks=_bind_a124_method(_a124_scan_daily_updown_locks,"scan_daily_updown_locks")
 @staticmethod
 def is_in_same_oracle_overlap_window(now_ts):from src.polymarket_research.riskless_protocol_v2_expansion import compute_min_4h_boundary_rem_sec as a;b=math.ceil(now_ts/9e2)*9e2;c=b-now_ts;d=math.ceil(now_ts/3600.)*3600.-now_ts;e=a(now_ts);return(8.<=c<=305.)or(8.<=d<=965.)or(8.<=e<=905.)
 async def discover_dominance_pairs(e,now_ts=None):
  r=float(now_ts if now_ts is not None else time.time())
  for v,(t,_)in list(e.dominance_pairs.items()):
   if t.end_ts<r-6e2:e.dominance_pairs.pop(v,None)
  for o,(l,_)in list(e.chainlink_open_cache.items()):
   if l<r-6e2:e.chainlink_open_cache.pop(o,None)
  s=e.__dict__.get("_strike_source")or{}
  for o,(l,_)in list(s.items()):
   if l<r-6e2:s.pop(o,None)
  for o,u in list(e._strike_fail_backoff_ts.items()):
   if float(u or.0)<r-7200.:e._strike_fail_backoff_ts.pop(o,None)
  b=int(math.ceil(r/9e2)*900);n=float(b)-r;g=int(math.ceil(r/3600.)*3600);p=float(g)-r;c=e.single_scan or("fetch_json"in e.__dict__);d=(b%3600)==0 and(5.<=n<=905.);f=5.<=p<=965.;j=305. if c else 335.
  if not(5.<=n<=j)and not((d or f)and not c):return
  k=datetime.fromtimestamp(r-5.,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
  async def h(asset):
   z=f"{asset}_{b}"
   if z in e.dominance_pairs:return
   E=DOMINANCE_SERIES_SLUGS[asset];y,B=await asyncio.gather(e._fetch_series(E["15m"],3,4.,k),e._fetch_series(E["5m"],3,4.,k));a=None;m=None
   if Z0(y,list):
    for I in y:
     F=parse_twap_candle_event(I,asset,"15m")
     if F and abs(F.end_ts-b)<=2.:a=F;break
   if Z0(B,list):
    for I in B:
     H=parse_twap_candle_event(I,asset,"5m")
     if H and abs(H.end_ts-b)<=2.:m=H;break
   if(a is None or m is None)and not c:
    if a is None:
     D=build_deterministic_updown_event_slug(asset,"15m",b)
     if D:
      w=await e.fetch_json(f"{GAMMA_URL}/events?slug={D}",timeout=3.5)
      if Z0(w,list)and w:
       A=parse_twap_candle_event(w[0],asset,"15m")
       if A and abs(A.end_ts-b)<=2.:a=A
    if m is None:
     G=build_deterministic_updown_event_slug(asset,"5m",b)
     if G:
      x=await e.fetch_json(f"{GAMMA_URL}/events?slug={G}",timeout=3.5)
      if Z0(x,list)and x:
       C=parse_twap_candle_event(x[0],asset,"5m")
       if C and abs(C.end_ts-b)<=2.:m=C
   if a and m and verify_same_oracle_pair(a,m):e.dominance_pairs[z]=(a,m)
  async def i(metal,metal_end_ts):
   w=f"{metal}_1h15m_{metal_end_ts}"
   if w in e.dominance_pairs:return
   z=METAL_DOMINANCE_SERIES_SLUGS[metal];m,a=await asyncio.gather(e._fetch_series(z["1h"],3,4.,k),e._fetch_series(z["15m"],3,4.,k));y=None;x=None
   if Z0(m,list):
    for C in m:
     B=parse_metal_forex_candle_event(C,metal,"1h")
     if B and abs(B.end_ts-metal_end_ts)<=2.:y=B;break
   if Z0(a,list):
    for C in a:
     A=parse_metal_forex_candle_event(C,metal,"15m")
     if A and abs(A.end_ts-metal_end_ts)<=2.:x=A;break
   if y and x and verify_same_oracle_pair(y,x):e.dominance_pairs[w]=(y,x)
  q=[]
  if 5.<=n<=j:q.extend(h(a)for a in DOMINANCE_ASSETS)
  if(d or f)and(not c or os.getenv("PM_FORCE_METAL_D1_TEST")=="1"):metal_end_ts=b if d else g;q.extend(i(m,metal_end_ts)for m in METAL_DOMINANCE_ASSETS)
  if q:await asyncio.gather(*q)
 def _strike_is_rest_verified(self,spec):
  b=f"{Z1(spec,'asset','')}_{Z1(spec,'horizon','')}_{int(Z1(spec,'start_ts',0)or 0)}";a=(self.__dict__.get("_strike_source")or{}).get(b)
  if Z1(spec,"asset","")in METAL_DOMINANCE_ASSETS and int(Z1(spec,"twap_lookback_sec",0)or 0)==0:return bool(a is None or a[1]=="GAMMA_METAL_VERIFIED")
  return bool(a is None or a[1]=="REST_VERIFIED")
 @staticmethod
 def _extract_gamma_own_price_to_beat(payload,*,request_url=None):
  e=payload[0]if Z0(payload,list)and payload else payload
  if not Z0(e,dict):return None
  if request_url and"slug="in request_url:
   a=request_url.split("slug=",1)[1].split("&",1)[0]
   if a and str(e.get("slug")or"")!=a:return None
  b=e.get("eventMetadata")
  if Z0(b,str):
   try:b=json.loads(b)
   except Z5:b=None
  if not Z0(b,dict):return None
  c=b.get("priceToBeat")
  if c is None:return None
  try:d=float(c)
  except(Z7,Z6):return None
  return d if(math.isfinite(d)and d>.0)else None
 async def get_authoritative_open_strike(c,spec):
  b=f"{spec.asset}_{spec.horizon}_{int(spec.start_ts)}";e=c.__dict__.setdefault("_strike_source",{});a=c.single_scan or("fetch_json"in c.__dict__);h=spec.asset in METAL_DOMINANCE_ASSETS and int(spec.twap_lookback_sec)==0;w=c.chainlink_open_cache.get(b)
  if w is not None:
   C=(e.get(b)or(.0,""))[1]
   if h:
    if C=="GAMMA_METAL_VERIFIED"or(a and b not in e):e[b]=(spec.end_ts,"GAMMA_METAL_VERIFIED");return w[1]
    c.chainlink_open_cache.pop(b,None)
   else:e[b]=(spec.end_ts,"REST_VERIFIED");return w[1]
  e[b]=(spec.end_ts,"PENDING");f=time.time()
  if h:
   if not a and f<spec.start_ts+4.:return None
   v=float(c._strike_fail_backoff_ts.get(b,.0)or.0)
   if not a and(f-v)<.75:return None
   y=build_prev_15m_gamma_event_url(spec)
   if a:j=parse_authoritative_open_price(await c.fetch_json(y,timeout=3.),request_url=y);q=None
   else:A=build_own_gamma_event_url(spec.asset,spec.horizon,spec.start_ts);B,D=await asyncio.gather(c.fetch_json(y,timeout=3.),c.fetch_json(A,timeout=3.));j=parse_authoritative_open_price(B,request_url=y);q=c._extract_gamma_own_price_to_beat(D,request_url=A)
   if j is not None and q is not None and abs(j-q)/max(1e-9,j)>1e-6:logger.error(f"[CRITICAL METAL STRIKE MISMATCH VETO] {spec.asset} {spec.horizon}: prev_15m finalPrice={j} != own Gamma priceToBeat={q}!");c._strike_fail_backoff_ts[b]=time.time();return None
   if j is not None:c.chainlink_open_cache[b]=(spec.end_ts,j);e[b]=(spec.end_ts,"GAMMA_METAL_VERIFIED");return j
   if not a:c._strike_fail_backoff_ts[b]=time.time()
   return None
  F=Z1(c,"_chainlink_ws",None)if not a else None;d=F.get_boundary_twap_60s(spec.asset,spec.start_ts,min_ticks=52)if F is not None else None
  if not c.single_scan and f<spec.start_ts+(.2 if d is not None else 2.):return None
  if not a and f<spec.start_ts+2. and d is not None:e[b]=(spec.end_ts,"WS_TWAP");return d
  if not a:
   r=float(c._strike_fail_backoff_ts.get(b,.0)or.0)
   if(f-r)<2.5:
    if d is not None:e[b]=(spec.end_ts,"WS_TWAP")
    return d
  u=build_crypto_price_query_url(spec);n=None;o=3 if(a or f<spec.start_ts+35.)else(2 if f<spec.start_ts+95. else 1);z=.3 if a else.12
  for s in range(o):
   E=await c.fetch_json(u,timeout=4. if a else 2.5);n=parse_authoritative_open_price(E,request_url=u)
   if n is not None:break
   if s+1<o:await asyncio.sleep(z*(s+1))
  g=c.single_scan or f>=spec.start_ts+335.;m=g or(n is None and f>=spec.start_ts+10.);i=False
  if m:
   G=build_prev_5m_gamma_event_url(spec);p=parse_authoritative_open_price(await c.fetch_json(G,timeout=4. if a else 2.5),request_url=G)
   if n is None and p is not None:n=p;i=True
   elif g and p is not None and abs(n-p)/max(1e-9,p)>1e-6:logger.error(f"[CRITICAL TWAP MISMATCH VETO] {spec.asset} {spec.horizon}: crypto-price TWAP={n} != Gamma prev_5m finalPrice={p}!");return None
   elif n is None and g and p is None and not c.single_scan:
    if not a:c._strike_fail_backoff_ts[b]=time.time()
    return None
  if n is None:
   if not a:
    c._strike_fail_backoff_ts[b]=time.time()
    if d is not None and f<spec.start_ts+335.:e[b]=(spec.end_ts,"WS_TWAP");return d
   H=c.__dict__.setdefault("_strike_fail_log_ts",{})
   if(f-float(H.get(b,.0)))>=60.:H[b]=f;logger.warning(f"[STRIKE LOOKUP FAILED] {spec.asset} {spec.horizon}: crypto-price + prev_5m Gamma returned no usable openPrice -> skipped (fail-closed).")
  if n is not None:
   x=[I for J,I in c.usd_spot_hist.get(spec.asset,())if(spec.start_ts-60.)<=J<=(spec.start_ts+5.)]
   if len(x)>=3 and not c.single_scan:
    k=sum(x)/len(x);t=.008 if not i else.0035
    if k>.0 and abs(n-k)/k>t:logger.error(f"[STRIKE TWAP VETO] {spec.asset} {spec.horizon}: strike {n} vs local 60s TWAP {k} > {int(t*10000)} bps");return None
   elif not(g or i):
    l=float(c.spots.get(spec.asset)or.0)
    if l>.0 and abs(n-l)/l>.015:logger.error(f"[STRIKE SANITY VETO] {spec.asset} {spec.horizon}: strike {n} vs spot {l} > 150 bps");return None
   c.chainlink_open_cache[b]=(spec.end_ts,n);e[b]=(spec.end_ts,"REST_VERIFIED")
  return n
 async def _passes_complement_anti_box_check(m,leg_a,leg_b,prefetched_books=None):
  t=str(leg_a.get("opp_token_id")or"");u=str(leg_b.get("opp_token_id")or"")
  if not t or not u:return False
  k=(prefetched_books or{}).get(t);l=(prefetched_books or{}).get(u)
  if not(Z0(k,dict)and Z0(l,dict)):k,l=await asyncio.gather(m.fetch_json(f"{CLOB_URL}/book?token_id={t}",timeout=3.),m.fetch_json(f"{CLOB_URL}/book?token_id={u}",timeout=3.))
  if not(Z0(k,dict)and Z0(l,dict)):return False
  a,_=extract_best_bid(k.get("bids")or[]);b,_=extract_best_bid(l.get("bids")or[]);w,_=m._best_ask_sz(k);x,_=m._best_ask_sz(l);n=str(leg_a.get("token_id")or"");o=str(leg_b.get("token_id")or"");h=(prefetched_books or{}).get(n)if n else None;i=(prefetched_books or{}).get(o)if o else None;r,_=extract_best_bid(h.get("bids")or[])if Z0(h,dict)else(.0,.0);s,_=extract_best_bid(i.get("bids")or[])if Z0(i,dict)else(.0,.0);p,_=m._best_ask_sz(h)if Z0(h,dict)else(.0,.0);q,_=m._best_ask_sz(i)if Z0(i,dict)else(.0,.0);B=Z0(h,dict)and.0<p<=.999;C=Z0(i,dict)and.0<q<=.999;e,f=B and r>=.88,C and s>=.88;y=e or(B and r>=.15 and b>.0);z=f or(C and s>=.15 and a>.0);D=a>.0 or(.0<w<=.12)or y;E=b>.0 or(.0<x<=.12)or z;H=lambda I,J,K,L:I if I>.0 else(min(J,round(1.-K,4))if(L and J>.0)else(round(1.-K,4)if L else J));F,G=H(a,w,r,y),H(b,x,s,z);d=F+G
  if Z0(h,dict)and Z0(i,dict):j=((p>.0 and a>.0 and(p+a)>1.015)or(q>.0 and b>.0 and(q+b)>1.015)or(a+b)>1.16 or d>1.18)
  else:j=(a+b)>1. or d>1.035
  c=(a<=.0 and b<=.0)and not(e or f)
  if not(D and E)or c or j:
   g=m.__dict__.setdefault("_anti_box_warn_ts",{});A=f"{t}:{u}";v=time.time()
   if(v-float(g.get(A,.0)))>=30.:
    if len(g)>512:g.clear()
    g[A]=v;logger.warning(f"[ANTI-BOX VETO] Rejected box {leg_a.get('label')}+{leg_b.get('label')}: complement bids={a:.3f}+{b:.3f}={a+b:.3f} (ub={d:.3f}, unverified or > 1.00)")
   return False
  return True
 async def open_shadow_two_leg_box(c,sleeve,dedupe_key,asset,title,leg_a,leg_b,bk_a,bk_b,close_ts,max_box_cost_net,extra):
  m=c._try_acquire_keys(dedupe_key)
  if not m:return False
  try:
   if sleeve in("CM_B3_PYTH_BARRIER_BOX","SP1_NBA_ZERO_FEE_BOX","SP3_SPORTS_CORRIDOR_DOMINANCE_BOX","NR_CONV_NO_BASKET_ARB"):
    await asyncio.sleep(.25);f=await c.fetch_books_batch([leg_a["token_id"],leg_b["token_id"]],timeout=3.);bk_a=f.get(leg_a["token_id"])or{};bk_b=f.get(leg_b["token_id"])or{}
    if not bk_a or not bk_b:return False
   i=bk_a.get("asks")or[];j=bk_b.get("asks")or[];g,_=extract_best_bid(bk_a.get("bids")or[]);h,_=extract_best_bid(bk_b.get("bids")or[]);a={}
   for d,l in BANKROLL_TICKETS.items():
    p=walk_equal_shares_dominance_box(i,j,target_budget_usd=l[sleeve],fee_rate_a=float(leg_a.get("fee_rate",CRYPTO_FEE_RATE)),fee_rate_b=float(leg_b.get("fee_rate",CRYPTO_FEE_RATE)),fee_exponent_a=float(leg_a.get("fee_exponent",1.)),fee_exponent_b=float(leg_b.get("fee_exponent",1.)),max_box_cost_net=max_box_cost_net,min_shares=8,min_box_notional_usd=7.)
    if p.get("filled"):a[d]=p
   if"T1000"not in a:return False
   b=a["T1000"];n=time.time();e=f"{sleeve}_{int(n)}_{dedupe_key[-10:]}";o={"position_id":e,"dedupe_key":dedupe_key,"sleeve":sleeve,"asset_or_city":asset,"title":title,"side":f"{leg_a.get('side','YES')}+{leg_b.get('side','NO')}","token_id":f"{leg_a['token_id']}|{leg_b['token_id']}","fee_rate":float(leg_a.get("fee_rate",CRYPTO_FEE_RATE)),"entry_ts":n,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":close_ts,"p_model_entry":1.,"entry_eff_px_t1000":b["eff_px"],"entry_vwap_t1000":b["vwap"],"realized_edge_t1000":b["riskless_floor_per_pair"],"entry_best_bid":round(g+h,4),"last_bid":round(g+h,4),"maker_tp_px":None,"tier_fills":a,"extra":{**extra,"leg_a":leg_a,"leg_b":leg_b},"status":"OPEN"};c.open_positions[e]=o
   for k in m:c.entered_keys.add(k)
   c._append_ledger({"event":"SHADOW_ENTRY",**o});logger.info(f"[ENTRY:{sleeve}] {title} | {b['shares']} pairs @ net=${b['eff_px']:.4f}");return True
  finally:c._release_inflight_keys(m)
 async def open_shadow_weather_slate(g,spec,slate_info,close_ts):
  b=str(slate_info.get("side")or"ALL_BUCKETS_YES");d=float(slate_info.get("guaranteed_payout_per_set")or 1.);f=f"W3_SLATE_{spec.event_id}"if b=="ALL_BUCKETS_YES"else f"W3_SLATE_NO_{spec.event_id}";n=g._try_acquire_keys(f)
  if not n:return False
  try:
   a=float(slate_info["sum_asks"]);j=slate_info["legs"];e=min(float(lg.get("ask_shares",lg.get("ask_yes_shares",.0)))for lg in j);c={}
   for h,l in BANKROLL_TICKETS.items():
    q=max(5.,min(e,math.floor(l["W3_WEATHER_SLATE_ARB"]/max(.1,a))));k=round(q*a,2)
    if q>=5. and k<=l["W3_WEATHER_SLATE_ARB"]*1.25:c[h]={"filled":True,"vwap":round(a,4),"eff_px":round(a,4),"spent_usd":k,"fee_usd":.0,"shares":q,"l1_usd":round(e*a,2)}
   if"T1000"not in c:return False
   p=time.time();i=f"W3_WEATHER_SLATE_ARB_{int(p)}_{spec.event_id[-6:]}";o={"position_id":i,"dedupe_key":f,"sleeve":"W3_WEATHER_SLATE_ARB","asset_or_city":f"{spec.city}_{spec.icao}","title":f"{spec.title} [Full-Slate {len(j)} Buckets {b}]","side":b,"token_id":"|".join(str(lg.get("token_id")or lg.get("yes_token"))for lg in j),"fee_rate":.0,"entry_ts":p,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":close_ts,"p_model_entry":round(d,4),"entry_eff_px_t1000":round(a,4),"entry_vwap_t1000":round(a,4),"realized_edge_t1000":round(d-a,4),"entry_best_bid":round(a,4),"last_bid":round(a,4),"maker_tp_px":None,"tier_fills":c,"extra":{"event_id":spec.event_id,"icao":spec.icao,"guaranteed_payout":d,"legs":j},"status":"OPEN"};g.open_positions[i]=o
   for m in n:g.entered_keys.add(m)
   g._append_ledger({"event":"SHADOW_ENTRY",**o});logger.info(f"[ENTRY:W3_WEATHER_SLATE_ARB] {o['title']} @ sum_asks=${a:.4f} (payout=${d:.2f})");return True
  finally:g._release_inflight_keys(n)
 async def open_shadow_dominance_box(l,asset,m15,m5,dom_info,prefetched_books=None,sleeve_override="D1_SAME_ORACLE_DOMINANCE_BOX",max_box_cost_override=.995):
  A="D1"if sleeve_override=="D1_SAME_ORACLE_DOMINANCE_BOX"else sleeve_override.split("_")[0]+"_"+sleeve_override.split("_")[1];m=f"{A}_{asset}_{m15.market_id}_{m5.market_id}";D=l._try_acquire_keys(m)
  if not D:return False
  try:
   b=dom_info["leg_a"];c=dom_info["leg_b"]
   if prefetched_books is not None:u,v=prefetched_books
   else:await asyncio.sleep(.05);u,v=await asyncio.gather(l.fetch_json(f"{CLOB_URL}/book?token_id={b['token_id']}",timeout=3.),l.fetch_json(f"{CLOB_URL}/book?token_id={c['token_id']}",timeout=3.))
   if not u or not v:return False
   n=u.get("asks")or[];o=v.get("asks")or[];x,_=extract_best_bid(u.get("bids")or[]);y,_=extract_best_bid(v.get("bids")or[]);i=l._strike_is_rest_verified(m15)and l._strike_is_rest_verified(m5);f=.86 if i else.9;a=walk_equal_shares_dominance_box(n,o,target_budget_usd=BANKROLL_TICKETS["T1000"][sleeve_override],fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),fee_exponent_a=float(b["fee_exponent"]),fee_exponent_b=float(c["fee_exponent"]),max_box_cost_net=max_box_cost_override,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=f)
   if not a.get("filled")and sleeve_override=="D1_4H_DOMINANCE_BOX":a=walk_equal_shares_dominance_box(n,o,target_budget_usd=BANKROLL_TICKETS["T100"][sleeve_override],fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),fee_exponent_a=float(b["fee_exponent"]),fee_exponent_b=float(c["fee_exponent"]),max_box_cost_net=max_box_cost_override,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=f)
   if not a.get("filled"):return False
   h=("4h"in(str(m15.horizon).lower(),str(m5.horizon).lower()))and(str(m15.horizon).lower()!=str(m5.horizon).lower());d=compute_d1_legging_drag_haircut(shares=float(a["shares"]),box_cost_net=float(a["box_cost_net"]),avail_a_shares=float(a["avail_a_shares"]),avail_b_shares=float(a["avail_b_shares"]),px_a=float(a["leg_a_walk"]["worst_px"]),px_b=float(a["leg_b_walk"]["worst_px"]),fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),is_4h_mixed=h)
   if d["legging_adjusted_net_ev_per_pair"]<=.0 and sleeve_override=="D1_4H_DOMINANCE_BOX":
    s=min(float(a["avail_a_shares"]),float(a["avail_b_shares"]));k=min(float(BANKROLL_TICKETS["T100"][sleeve_override]),max(8.,math.floor(s/2.3)*float(a["box_cost_net"])));g=walk_equal_shares_dominance_box(n,o,target_budget_usd=k,fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),fee_exponent_a=float(b["fee_exponent"]),fee_exponent_b=float(c["fee_exponent"]),max_box_cost_net=max_box_cost_override,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=f)
    if g.get("filled"):
     p=compute_d1_legging_drag_haircut(shares=float(g["shares"]),box_cost_net=float(g["box_cost_net"]),avail_a_shares=float(g["avail_a_shares"]),avail_b_shares=float(g["avail_b_shares"]),px_a=float(g["leg_a_walk"]["worst_px"]),px_b=float(g["leg_b_walk"]["worst_px"]),fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),is_4h_mixed=h)
     if p["legging_adjusted_net_ev_per_pair"]>.0:a=g;d=p
   if d["legging_adjusted_net_ev_per_pair"]<=.0:logger.info(f"[SHADOW LEGGING PARITY REJECT] {asset} {sleeve_override}: box_net=${a['box_cost_net']:.4f} depth_mult={d['min_depth_mult']:.2f}x drag={d['legging_drag_per_pair']:.4f}/pair -> adj_ev={d['legging_adjusted_net_ev_per_pair']:+.4f}/pair <= 0");return False
   j={};e={}
   for q,C in BANKROLL_TICKETS.items():
    r=walk_equal_shares_dominance_box(n,o,target_budget_usd=C[sleeve_override],fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),fee_exponent_a=float(b["fee_exponent"]),fee_exponent_b=float(c["fee_exponent"]),max_box_cost_net=max_box_cost_override,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=f)
    if sleeve_override=="D1_4H_DOMINANCE_BOX"and(not r.get("filled")or float(r.get("shares")or.0)>float(a.get("shares")or.0)):r=dict(a)
    if r.get("filled"):j[q]=r;w=compute_d1_legging_drag_haircut(shares=float(r["shares"]),box_cost_net=float(r["box_cost_net"]),avail_a_shares=float(r["avail_a_shares"]),avail_b_shares=float(r["avail_b_shares"]),px_a=float(r["leg_a_walk"]["worst_px"]),px_b=float(r["leg_b_walk"]["worst_px"]),fee_rate_a=float(b["fee_rate"]),fee_rate_b=float(c["fee_rate"]),is_4h_mixed=h);e[q]=float(w["legging_drag_usd"])
   if"T1000"not in j:return False
   E=time.time();t=f"{sleeve_override}_{int(E)}_{m5.market_id[-6:]}";z=f"{asset} {dom_info['regime']} [{dom_info['k_low']:.4f} .. {dom_info['k_high']:.4f}]";F={"position_id":t,"dedupe_key":m,"sleeve":sleeve_override,"asset_or_city":asset,"title":z,"side":f"{b['label']}+{c['label']}","token_id":f"{b['token_id']}|{c['token_id']}","fee_rate":float(b["fee_rate"]),"entry_ts":E,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":m5.end_ts,"p_model_entry":1.,"entry_eff_px_t1000":a["eff_px"],"entry_vwap_t1000":a["vwap"],"realized_edge_t1000":a["riskless_floor_per_pair"],"legging_adjusted_edge_t1000":d["legging_adjusted_net_ev_per_pair"],"entry_best_bid":round(x+y,4),"last_bid":round(x+y,4),"maker_tp_px":None,"tier_fills":j,"extra":{"is_dominance_box":True,"regime":dom_info["regime"],"k_low":dom_info["k_low"],"k_high":dom_info["k_high"],"corridor_bps":dom_info["corridor_bps"],"m15_horizon":m15.horizon,"m15_market_id":m15.market_id,"m15_start_iso":m15.start_iso,"m15_end_iso":m15.end_iso,"m5_horizon":m5.horizon,"m5_market_id":m5.market_id,"leg_a":b,"leg_b":c,"legging_drag_ref":d,"legging_drag_usd_by_tier":e},"status":"OPEN"};l.open_positions[t]=F
   for B in D:l.entered_keys.add(B)
   l._append_ledger({"event":"SHADOW_ENTRY",**F});logger.info(f"[ENTRY:{sleeve_override}] {z} | {a['shares']} pairs @ net=${a['eff_px']:.4f} (floor=${a['riskless_floor_per_pair']:+.4f}/pair, min_profit=${a['guaranteed_min_profit_usd']:+.2f})");return True
  finally:l._release_inflight_keys(D)
 def _d1_live_max_box_cost(self,*,zero_fee=False,rem_tte_sec=None):
  a=.985
  try:
   e=Path(os.getenv("POLYMARKET_RISK_CONFIG",str(PROJECT_ROOT/"config/polymarket_risk_config.json")));f=json.loads(e.read_text(encoding="utf-8"));v=float(f.get("d1_max_box_cost_net",.985))
   if.86<=v<=.995:a=v
  except Z5:pass
  if zero_fee:
   b=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});d=float(b.get("d1_short_tte_threshold_sec",180.));c=min(.995,max(.985,float(b.get("d1_short_tte_max_box_cost_net",.9925))))
   if rem_tte_sec is not None and.0<float(rem_tte_sec)<=d:return max(a,c)
   return max(a,.99)
  return a
 @staticmethod
 def resolve_2026_maker_rebate_share(asset_str,sleeve_str=""):
  a=str(asset_str or"").strip().upper();b=str(sleeve_str or"").strip().upper()
  if a in{"BTC","ETH","SOL","XRP","DOGE","BNB","HYPE","ZEC"}or b.startswith("CRY_"):return.2
  if(b.startswith(("SP","CL1","TEN1","AFF1","SOC","NFL_","API1","ESPORTS","DC1","LP_COMP1"))or a in{"NBA","NFL","NHL","MLB","EPL","UCL","ATP","WTA","SOCCER","ESPORTS","CS2","LOL","DOTA2","VALORANT"}):return.15
  return.25
 @staticmethod
 def compute_live_8e_clinch_max_eff_px(max_eff_base,p_lock=1.,rem_sec=1800.,*,zero_fee=False):
  a=float(max_eff_base);c=float(p_lock)
  if c<.999:return a
  b=float(rem_sec)
  if c<1.-1e-9:
   if.0<b<=3600.:return max(a,.994)
   if 3600.<b<=14400.:return max(a,.992)
   return a
  if.0<b<=7200.:return max(a,.998 if zero_fee else.996)
  if 7200.<b<=14400.:return max(a,.994)
  if zero_fee and 14400.<b<=28800.:return max(a,.992)
  return a
 def _live_emit_preflight(b,key,close_ts,now_ts,*,min_rem=.0,cooldown=15.):
  a=LIVE_POLYMARKET_DIR/"d1_live_box_candidates.jsonl"
  if STATE_FILE!=(DATA_DIR/"alpha124_shadow_state.json")and D1_LIVE_CANDIDATES_FILE==a:return None
  if not(b.single_scan or("fetch_json"in b.__dict__)):
   now_ts=time.time()
   if min_rem>.0 and float(close_ts-now_ts)<min_rem:return None
  elif min_rem>=25. and float(close_ts-now_ts)<min_rem:return None
  if(now_ts-float(b._last_d1_live_emit_ts.get(key,.0)or.0))<cooldown:return None
  return now_ts,float(close_ts-now_ts),a
 def _resolve_d1_live_clip_budget_usd(self,asset,*,is_4h_mixed=False):
  d=max(10.,float(self._resolve_gatling_starting_nav_usd(default_nav_usd=160.)));c=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{})or{};f=min(.15,max(.01,float(c.get("max_correlated_oracle_event_nav_pct",.15)or.15)));g=round(d*f,2);h=float(c.get("gatling_base_clip_d1_usd",22.)or 22.);b=min(.9,max(.35,float(c.get("gatling_concave_exp",.65)or.65)));a=round(h*((d/60.92)**b),2)
  if is_4h_mixed:a=round(a*.6,2)
  e=float(EMPIRICAL_BOX_ASSET_CAPS_USD.get(str(asset or"").strip().upper(),22.));return round(max(5.,min(a,g,e)),2)
 def _walk_d1_live_clip_with_fallback(self,bk_a,bk_b,leg_a,leg_b,*,primary_budget_usd,max_box_cost_net,is_4h_mixed):
  b,c=bk_a.get("asks")or[],bk_b.get("asks")or[];d,e=float(leg_a["fee_rate"]),float(leg_b["fee_rate"]);g,h=float(leg_a["fee_exponent"]),float(leg_b["fee_exponent"]);a=[float(primary_budget_usd)]
  if float(primary_budget_usd)>22.:a.append(20.)
  a.extend((10.,7.25))
  for f in a:
   w=walk_equal_shares_dominance_box(b,c,f,d,e,fee_exponent_a=g,fee_exponent_b=h,max_box_cost_net=max_box_cost_net,min_shares=5,min_box_notional_usd=4.85,min_box_cost_net=.86)
   if w.get("filled")and float(compute_d1_legging_drag_haircut(shares=float(w["shares"]),box_cost_net=float(w["box_cost_net"]),avail_a_shares=float(w["avail_a_shares"]),avail_b_shares=float(w["avail_b_shares"]),px_a=float(w["leg_a_walk"]["worst_px"]),px_b=float(w["leg_b_walk"]["worst_px"]),fee_rate_a=d,fee_rate_b=e,is_4h_mixed=is_4h_mixed).get("legging_adjusted_net_ev_per_pair")or.0)>.0:return w
  return{"filled":False}
 def emit_live_d1_box_candidate(f,m15,m5,dom_info,w_live,now_ts,*,is_quiet_book=False,sleeve_source="D1_SAME_ORACLE_DOMINANCE_BOX"):
  m=f"{m15.asset}_{m15.market_id}_{m5.market_id}";u=f._live_emit_preflight(m,m5.end_ts,now_ts,min_rem=16.,cooldown=10.)
  if u is None:return False
  now_ts,e,h=u;d=bool(f._strike_is_rest_verified(m15)and f._strike_is_rest_verified(m5))
  if not d:f._record_zero_fill_model_reason("UNVERIFIED_D1_STRIKE_SOURCE",sleeve_source);return False
  a=dom_info["leg_a"];b=dom_info["leg_b"];r=w_live["leg_a_walk"];s=w_live["leg_b_walk"];n=("4h"in(str(m15.horizon).lower(),str(m5.horizon).lower()))and(str(m15.horizon).lower()!=str(m5.horizon).lower());i=compute_d1_legging_drag_haircut(shares=float(w_live["shares"]),box_cost_net=float(w_live["box_cost_net"]),avail_a_shares=float(w_live["avail_a_shares"]),avail_b_shares=float(w_live["avail_b_shares"]),px_a=float(r["worst_px"]),px_b=float(s["worst_px"]),fee_rate_a=float(a["fee_rate"]),fee_rate_b=float(b["fee_rate"]),is_4h_mixed=n)
  if i["legging_adjusted_net_ev_per_pair"]<=.0:f._record_zero_fill_model_reason("D1_LEGGING_EV_NONPOSITIVE",sleeve_source);return False
  f._last_d1_live_emit_ts[m]=now_ts
  for q,p in list(f._last_d1_live_emit_ts.items()):
   if(now_ts-p)>1200.:f._last_d1_live_emit_ts.pop(q,None)
  o="D1_4H_LIVE"if str(m15.horizon).lower()=="4h"else"D1_LIVE";l=max(float(a["fee_rate"]),float(b["fee_rate"]))==.0;e=float(m5.end_ts-now_ts);c=f._d1_live_max_box_cost(zero_fee=l,rem_tte_sec=e)
  if is_quiet_book and f.is_sleeve_grad8_ready("D1_QUIET_BOOK_BOX"):c=max(c,.989)
  j=round(float(w_live["shares"])*max(.0,1.-float(w_live["box_cost_net"])),4);k=round(min(float(w_live["avail_a_shares"])*float(r["worst_px"]),float(w_live["avail_b_shares"])*float(s["worst_px"])),2);t={"box_id":f"{o}_{m15.asset}_{int(m5.end_ts)}_{m5.market_id[-5:]}","dedupe_key":f"D1_{m15.asset}_{m15.market_id}_{m5.market_id}","box_type":"DOMINANCE_BOX","opportunity_class":"CLASS_A","rule_verified":True,"strike_sources_verified":d,"min_state_net_payoff_usd":j,"ts_unix":round(now_ts,3),"asset":m15.asset,"regime":dom_info["regime"],"pair_horizons":f"{m15.horizon}_{m5.horizon}","sleeve_source":str(sleeve_source),"is_quiet_book":bool(is_quiet_book),"is_zero_fee":l,"fee_rate_bps":int(round(max(float(a["fee_rate"]),float(b["fee_rate"]))*1e4)),"tte_hours":round(max(.0,e)/3600.,4),"best_ask":round(float(w_live["box_cost_net"]),4),"ask_depth_usd":k,"volume_24hr":round(max(.0,float(Z1(m15,"volume_24hr",.0)or.0),float(Z1(m5,"volume_24hr",.0)or.0)),2),"k_low":dom_info["k_low"],"k_high":dom_info["k_high"],"corridor_bps":dom_info["corridor_bps"],"expiry_ts":float(m5.end_ts),"rem_sec":round(e,2),"shares":int(w_live["shares"]),"net_paired_shares":float(w_live.get("net_paired_shares",w_live["shares"])),"leg_a_gross_shares":float(w_live.get("leg_a_gross_shares",w_live["shares"])),"leg_b_gross_shares":float(w_live.get("leg_b_gross_shares",w_live["shares"])),"box_cost_net":float(w_live["box_cost_net"]),"legging_drag_per_pair":i["legging_drag_per_pair"],"legging_adjusted_net_ev_per_pair":i["legging_adjusted_net_ev_per_pair"],"max_box_cost_net":c,"leg_a_token_id":str(a["token_id"]),"leg_a_opp_token_id":str(a.get("opp_token_id")or""),"leg_a_label":str(a["label"]),"leg_a_side":str(a["side"]),"leg_a_horizon":str(a["horizon"]),"leg_a_market_id":str(a["market_id"]),"leg_a_condition_id":str(a["condition_id"]),"leg_a_strike":float(a["strike"]),"leg_a_limit_price":float(r["worst_px"]),"leg_a_avail_shares":float(w_live["avail_a_shares"]),"leg_a_fee_rate":float(a["fee_rate"]),"leg_a_fee_exponent":float(a["fee_exponent"]),"leg_a_neg_risk":bool(a["neg_risk"]),"leg_b_token_id":str(b["token_id"]),"leg_b_opp_token_id":str(b.get("opp_token_id")or""),"leg_b_label":str(b["label"]),"leg_b_side":str(b["side"]),"leg_b_horizon":str(b["horizon"]),"leg_b_market_id":str(b["market_id"]),"leg_b_condition_id":str(b["condition_id"]),"leg_b_strike":float(b["strike"]),"leg_b_limit_price":float(s["worst_px"]),"leg_b_avail_shares":float(w_live["avail_b_shares"]),"leg_b_fee_rate":float(b["fee_rate"]),"leg_b_fee_exponent":float(b["fee_exponent"]),"leg_b_neg_risk":bool(b["neg_risk"])};from src.polymarket_research.riskless_protocol_v2_expansion import attach_ws_books_and_write_d1_cand as g;return f._record_live_bridge_emit(sleeve_source,g(f,t,a,b,D1_LIVE_CANDIDATES_FILE,h))
 def _record_live_bridge_emit(b,sleeve_source,ok):
  if ok:b._live_bridge_emits_total=int(Z1(b,"_live_bridge_emits_total",0)or 0)+1;a=b.__dict__.setdefault("_live_bridge_emits_by_sleeve",{});c=str(sleeve_source or"UNKNOWN");a[c]=int(a.get(c,0)or 0)+1;b._live_bridge_last_emit_ts=round(time.time(),3)
  return bool(ok)
 @staticmethod
 def _infer_2l_default_fee_rate(asset="",sleeve_source=""):
  a=str(sleeve_source or"").upper()
  if"ZERO_FEE"in a or"ZEROFEE"in a:return.0
  b=str(asset or"").strip().upper()
  if b in{"BTC","ETH","SOL","XRP","DOGE","BNB","HYPE","SUI","AVAX","LINK","ZEC"}:return CRYPTO_FEE_RATE
  if any(b.startswith(p)for p in("BTC_","ETH_","SOL_","XRP_","DOGE_","BNB_","HYPE_")):return CRYPTO_FEE_RATE
  if b in{"","UNKNOWN"}and"D1_"in a:return CRYPTO_FEE_RATE
  return.0
 @classmethod
 def _walk_2l_live_clip(cls,bk_a,bk_b,leg_a,leg_b,max_cap,min_box_cost_net=.0,*,default_fee_rate=None,nav_usd=None,is_instant_merge=False):from src.polymarket_research.riskless_protocol_v2_expansion import walk_2l_live_clip_with_seed_fallback as a;b=(float(default_fee_rate)if default_fee_rate is not None else(.0 if("fee_rate"in leg_a or"fee_rate"in leg_b)else CRYPTO_FEE_RATE));return a(bk_a,bk_b,leg_a,leg_b,max_cap,min_box_cost_net=min_box_cost_net,default_fee_rate=b,nav_usd=nav_usd,is_instant_merge=is_instant_merge)
 def emit_live_two_leg_box_candidate(a,*,sleeve_source,box_type,asset,dedupe_key,leg_a,leg_b,bk_a,bk_b,close_ts,now_ts,k_low=1e2,k_high=1e2,max_box_cost_override=None,extra_fields=None):
  P=a._live_emit_preflight(dedupe_key,close_ts,now_ts,min_rem=25.,cooldown=15.)
  if P is None:return False
  now_ts,h,l=P
  if sleeve_source=="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"and str(box_type).upper()=="CALENDAR_MONO":box_type="MACRO_DOMINANCE"
  s=a._infer_2l_default_fee_rate(asset=asset,sleeve_source=sleeve_source);m=float(leg_a["fee_rate"])if leg_a.get("fee_rate")is not None else s;n=float(leg_b["fee_rate"])if leg_b.get("fee_rate")is not None else s;J=float(leg_a.get("fee_exponent",1.));K=float(leg_b.get("fee_exponent",1.));z={**leg_a,"fee_rate":m,"fee_exponent":J};A={**leg_b,"fee_rate":n,"fee_exponent":K};g=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{});c=(box_type=="COMPLETE_SET"and sleeve_source in{"C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET"}and max(m,n)==.0 and not bool(leg_a.get("neg_risk"))and not bool(leg_b.get("neg_risk"))and bool(str(leg_a.get("condition_id")or"").strip())and str(leg_a.get("condition_id")or"").strip()==str(leg_b.get("condition_id")or"").strip()and bool(g.get("enable_zerofee1_mergeable_sweeper",True))and bool(g.get("enable_c1_gasless_batch_merge",True)))
  if sleeve_source=="COND1_MACRO_PARTITION_BOX":F=a.is_sleeve_grad8_ready("COND1_MACRO_PARTITION_BOX");d=(.992 if h<=172800. else(.99 if h<=4.32e5 else.988))if F else.985
  elif box_type=="BARRIER_MONO":d=.993
  elif c:d=round(1.-max(.001,float(g.get("zerofee1_min_net_edge_bps",15.)or 15.)/1e4),4)
  elif max(m,n)==.0 and(a.is_sleeve_grad8_ready(sleeve_source)or a._can_emit_zero_loss_math_live(sleeve_source,close_ts,now_ts))and h<=(604800. if sleeve_source in{"LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG","CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX","LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX","CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION","XV_SUBSET_NO_2LEG_BOX","ZEROFEE1_C1_COMPLETE_SET"}else 172800.):d=.992
  else:d=.99 if max(m,n)==.0 else.988
  if max_box_cost_override is not None:d=min(.999 if c else d,float(max_box_cost_override))
  b=a._walk_2l_live_clip(bk_a,bk_b,z,A,d,min_box_cost_net=.86,default_fee_rate=s,nav_usd=a._resolve_gatling_starting_nav_usd(default_nav_usd=160.),is_instant_merge=bool(c))
  if not b.get("filled"):a._record_zero_fill_model_reason("2L_BOX_DEPTH_OR_CAP_NOT_MET",sleeve_source);return False
  if len(a._last_d1_live_emit_ts)>256:a._last_d1_live_emit_ts={k:v for k,v in a._last_d1_live_emit_ts.items()if(now_ts-float(v))<=1200.}
  a._last_d1_live_emit_ts[dedupe_key]=now_ts;Q=b["leg_a_walk"];R=b["leg_b_walk"];N,_=a._best_ask_sz(bk_a);O,_=a._best_ask_sz(bk_b);C,_=extract_best_bid(bk_a.get("bids")or[]);D,_=extract_best_bid(bk_b.get("bids")or[]);x=bool(C>.0 and D>.0 and(N-C)<=.041 and(O-D)<=.041 and(max(m,n)==.0 or(now_ts-float(a._last_any_shock_ts_by_asset.get(str(asset),.0)or.0))>=4.));H=round(abs(k_high-k_low)/max(1e-9,k_low)*1e4,2)if k_low>0 else.0;o=max(m,n);p=round(min(float(b["avail_a_shares"])*float(Q["worst_px"]),float(b["avail_b_shares"])*float(R["worst_px"])),2);y=round(max(.0,float(leg_a.get("volume_24hr")or leg_a.get("volume24hr")or.0),float(leg_b.get("volume_24hr")or leg_b.get("volume24hr")or.0)),2);i={"box_id":f"{box_type}_LIVE_{asset}_{int(close_ts)}_{str(leg_a.get('market_id','0'))[-5:]}","dedupe_key":dedupe_key,"box_type":str(box_type),"opportunity_class":"CLASS_A","ts_unix":round(now_ts,3),"asset":str(asset),"regime":f"{box_type}_{leg_a.get('label','A')}_PLUS_{leg_b.get('label','B')}","pair_horizons":str(box_type).lower(),"sleeve_source":str(sleeve_source),"is_quiet_book":x,"is_zero_fee":bool(o<=1e-9),"fee_rate_bps":int(round(o*1e4)),"tte_hours":round(max(.0,float(h))/3600.,4),"best_ask":round(float(b["box_cost_net"]),4),"ask_depth_usd":p,"volume_24hr":y,"leg_count":2,"k_low":float(k_low),"k_high":float(k_high),"corridor_bps":H,"expiry_ts":float(close_ts),"rem_sec":round(h,2),"shares":int(b["shares"]),"net_paired_shares":float(b.get("net_paired_shares",b["shares"])),"leg_a_gross_shares":float(b.get("leg_a_gross_shares",b["shares"])),"leg_b_gross_shares":float(b.get("leg_b_gross_shares",b["shares"])),"box_cost_net":float(b["box_cost_net"]),"max_box_cost_net":d,"leg_a_token_id":str(leg_a["token_id"]),"leg_a_opp_token_id":str(leg_a.get("opp_token_id")or""),"leg_a_label":str(leg_a.get("label")or leg_a.get("side")or"YES"),"leg_a_side":str(leg_a.get("side")or"YES"),"leg_a_horizon":str(leg_a.get("horizon")or box_type.lower()),"leg_a_market_id":str(leg_a.get("market_id")or""),"leg_a_condition_id":str(leg_a.get("condition_id")or""),"leg_a_strike":float(leg_a.get("strike")or k_low),"leg_a_limit_price":float(Q["worst_px"]),"leg_a_avail_shares":float(b["avail_a_shares"]),"leg_a_fee_rate":m,"leg_a_fee_exponent":J,"leg_a_neg_risk":bool(leg_a["neg_risk"])if Z0(leg_a.get("neg_risk"),bool)else False,"leg_a_expiry_ts":float(leg_a.get("end_ts")or close_ts),"leg_b_token_id":str(leg_b["token_id"]),"leg_b_opp_token_id":str(leg_b.get("opp_token_id")or""),"leg_b_label":str(leg_b.get("label")or leg_b.get("side")or"NO"),"leg_b_side":str(leg_b.get("side")or"NO"),"leg_b_horizon":str(leg_b.get("horizon")or box_type.lower()),"leg_b_market_id":str(leg_b.get("market_id")or""),"leg_b_condition_id":str(leg_b.get("condition_id")or""),"leg_b_strike":float(leg_b.get("strike")or k_high),"leg_b_limit_price":float(R["worst_px"]),"leg_b_avail_shares":float(b["avail_b_shares"]),"leg_b_fee_rate":n,"leg_b_fee_exponent":K,"leg_b_neg_risk":bool(leg_b["neg_risk"])if Z0(leg_b.get("neg_risk"),bool)else False,"leg_b_expiry_ts":float(leg_b.get("end_ts")or close_ts)}
  if Z0(extra_fields,dict):i.update(extra_fields)
  f=sleeve_source=="XV_SUBSET_NO_2LEG_BOX"and str(box_type)=="NEGRISK_2LEG"and str(leg_a.get("side")or"").upper()=="NO"and str(leg_b.get("side")or"").upper()=="NO"
  if sleeve_source in{"CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX","COND1_MACRO_PARTITION_BOX","C1_BINARY_COMPLETE_SET","ZEROFEE1_C1_COMPLETE_SET","XV_SUBSET_NO_2LEG_BOX","D1_SAME_ORACLE_DOMINANCE_BOX","D1_4H_DOMINANCE_BOX","D1_QUIET_BOOK_BOX","B3_BARRIER_MONO_BOX","SP1_NBA_ZERO_FEE_BOX","SP3_SPORTS_CORRIDOR_DOMINANCE_BOX","SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX","LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX","LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG","AFF1_FROZEN_SUBPERIOD_COLLAPSE","FED1_CENTRAL_BANK_LP_BOX","N1_NEGRISK_CROSS_BOX","TAIL_BOUNDARY_001_ARB","YIELD_STACKED_CARRY_BOX","GAS_CROSS_HORIZON_AND_LADDER_R0","V7_MBKT_INTERVAL_PARTITION","V7_FRECHET_POLYTOPE_ARB","WX_HIGH_LOW_NEGRISK_CORRIDOR_R0"}and(f or not(bool(leg_a.get("neg_risk_augmented"))or bool(leg_b.get("neg_risk_augmented"))or bool(i.get("neg_risk_augmented")))):
   E=round(float(b["shares"])*(1.-float(b["box_cost_net"])),4);w=((str(leg_a.get("condition_id")or"")==str(leg_b.get("condition_id")or"")and str(leg_a.get("market_id")or"")==str(leg_b.get("market_id")or""))if box_type=="COMPLETE_SET"else(str(leg_a.get("market_id")or"")!=str(leg_b.get("market_id")or"")));q=(float(i.get("middle_width_pts",.0)or.0)>=-1e-9 if str(box_type)=="SPORTS_CORRIDOR"else not(k_low>.0 and k_high>.0 and float(k_low)>float(k_high)+1e-9))
   if E>.0 and str(leg_a.get("token_id")or"")!=str(leg_b.get("token_id")or"")and w and q:i["rule_verified"]=True;i["min_state_net_payoff_usd"]=E;i.setdefault("neg_risk_augmented",False)
  if not a.single_scan and a._ws_books:
   j=[str(leg_a["token_id"]),str(leg_b["token_id"])]
   if str(box_type)!="COMPLETE_SET":
    for L in(str(leg_a.get("opp_token_id")or""),str(leg_b.get("opp_token_id")or"")):
     if L:j.append(L)
   G={str(leg_a["token_id"]),str(leg_b["token_id"])};r=Z1(a,"_ws_rest_seeded",set())
   if all(t_x in a._ws_books and t_x not in r and((now_ts-a._ws_books[t_x][0])<=2.5 or a._is_ws_book_live_on_healthy_shard(t_x,float(a._ws_books[t_x][0]),now_ts,max_shard_silence_sec=5.))and bool(a._ws_books[t_x][1].get("asks"))and(t_x not in G or bool(a._ws_books[t_x][1].get("bids")or a._ws_books[t_x][1].get("asks")))for t_x in j):i["ws_books"]={t_x:{"bids":(a._ws_books[t_x][1].get("bids")or[])[:12],"asks":(a._ws_books[t_x][1].get("asks")or[])[:12],"_ws_ts":round(float(a._ws_books[t_x][0]),3),"liveness_ts":round(now_ts,3)}for t_x in j};i["ws_books_ts"]=round(min(a._ws_books[t_x][0]for t_x in j),3)
  try:
   try:import orjson as _orj;B=_orj.dumps(i)+b"\n";u=B.decode("utf-8")
   except Z5:u=json.dumps(i,separators=(",",":"))+"\n";B=u.encode("utf-8")
   if os.name!="nt"and D1_LIVE_CANDIDATES_FILE==l:
    if not str(D1_LIVE_CANDIDATES_FILE).startswith("/tmp/")and not a.single_scan:
     from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_strict_pure_riskless_candidate as e;I,_=e(i,GLOBAL_GOVERNANCE_MANAGER.snapshot)
     if not I:return False
    try:
     import socket;t=Z1(a,"_d1_ipc_sock",None)
     if t is None:t=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);t.setblocking(False);a._d1_ipc_sock=t
     M=os.environ.get("POLYMARKET_D1_IPC_SOCKET_NAME","polymarket_d1_box_notify");t.sendto(B,f"\x00{M}".encode("utf-8"))
    except Z5:pass
   D1_LIVE_CANDIDATES_FILE.parent.mkdir(parents=True,exist_ok=True)
   with open(D1_LIVE_CANDIDATES_FILE,"a",encoding="utf-8")as S:S.write(u)
   return a._record_live_bridge_emit(sleeve_source,True)
  except Z5:return False
 def _enrich_single_leg_book_meta(g,bk_win,*,market_id,fee_rate,close_ts,now_ts,max_ask_cap=.999):
  a=dict(bk_win.get("_s2_meta")or{})if Z0(bk_win.get("_s2_meta"),Mapping)else{};d,_=g._best_ask_sz(bk_win);b=.0
  for k in bk_win.get("asks")or():
   if not Z0(k,Mapping):continue
   try:l=float(k.get("price")or.0);m=float(k.get("size")or.0)
   except(Z7,Z6):continue
   if.0<l<=max(.999,float(max_ask_cap)+.002)and m>.0:b+=l*m
  c=float(a.get("volume_24hr")if a.get("volume_24hr")is not None else(a.get("volume24hr")if a.get("volume24hr")is not None else(a.get("volume_24h_usd")or.0)))
  if c<=.0 and Z0(Z1(g,"uma_proposed_markets",None),Mapping):
   f=g.uma_proposed_markets.get(str(market_id))
   if Z0(f,Mapping):c=max(.0,float(f.get("volume24hr")or f.get("volumeNum")or f.get("volume")or.0))
  h=max(.0,float(a.get("leg_a_market_fee_rate")or a.get("fee_rate")or a.get("leg_a_fee_rate")or(float(a.get("fee_rate_bps")or a.get("feeRateBps")or.0)/1e4)or fee_rate or.0));e=bool(h>1e-9 or a.get("feesEnabled")is True or a.get("market_fees_enabled")is True);i=round(max(.0,float(close_ts)-float(now_ts))/3600.,4);a.setdefault("best_ask",round(d,4)if d<1. else 1.);a["ask_depth_usd"]=round(max(float(a.get("ask_depth_usd")or.0),b),2);a["volume_24hr"]=round(max(.0,c),2)
  if c>.0 and"volume24hr"not in a:a["volume24hr"]=round(c,2)
  a.setdefault("is_zero_fee",not e);a.setdefault("fee_rate_bps",int(round(h*1e4)));a["tte_hours"]=i;j=dict(bk_win);j["_s2_meta"]=a;return j
 def emit_live_single_leg_lock_candidate(c,*,sleeve_source,asset,dedupe_key,token_id,opp_token_id,market_id,condition_id,side_label,display_label,bk_win,bk_opp,fee_rate,fee_exponent,neg_risk,close_ts,now_ts,max_lock_eff_px,max_opp_bid=.025,hold_to_maturity=False,p_model=1.,event_id="",pair_dedupe_key="",deterministic_clinch_verified=None):from src.polymarket_research.riskless_protocol_v2_expansion import emit_single_leg_lock_cand_impl as a;b=(c._enrich_single_leg_book_meta(bk_win,market_id=market_id,fee_rate=fee_rate,close_ts=close_ts,now_ts=now_ts,max_ask_cap=max_lock_eff_px)if Z0(bk_win,dict)else bk_win);return c._bridge_call(a,sleeve_source=sleeve_source,asset=asset,dedupe_key=dedupe_key,token_id=token_id,opp_token_id=opp_token_id,market_id=market_id,condition_id=condition_id,side_label=side_label,display_label=display_label,bk_win=b,bk_opp=bk_opp,fee_rate=fee_rate,fee_exponent=fee_exponent,neg_risk=neg_risk,close_ts=close_ts,now_ts=now_ts,max_lock_eff_px=max_lock_eff_px,max_opp_bid=max_opp_bid,hold_to_maturity=hold_to_maturity,p_model=p_model,extract_best_bid_fn=extract_best_bid,walk_l2_fn=walk_l2_book_asks_depth_capped,event_id=event_id,pair_dedupe_key=pair_dedupe_key,deterministic_clinch_verified=deterministic_clinch_verified)
 def _record_zero_fill_model_reason(self,reason,sleeve=""):m=self.__dict__.setdefault("_zero_fill_model_reasons",{});a=f"{sleeve}:{reason}"if sleeve else str(reason);m[a]=int(m.get(a,0)or 0)+1
 def _bridge_call(b,impl_fn,**kw):
  from src.polymarket_research.riskless_protocol_v2_expansion import is_alpha124_strict_r1_blocked as a;c=str(kw.get("sleeve_source")or"").strip().upper()
  if a(c,Z1(GLOBAL_GOVERNANCE_MANAGER,"snapshot",None)or{}):b._record_zero_fill_model_reason("STRICT_R0_GUARDED_R1_QUARANTINED",c);return False
  kw.setdefault("cand_file",D1_LIVE_CANDIDATES_FILE);kw.setdefault("default_cand_path",LIVE_POLYMARKET_DIR/"d1_live_box_candidates.jsonl");kw.setdefault("state_file",STATE_FILE);kw.setdefault("default_state_path",DATA_DIR/"alpha124_shadow_state.json");return b._record_live_bridge_emit(c,impl_fn(b,**kw))
 def emit_live_special_v2_box_candidate(self,*,box_type,sleeve_source,asset,dedupe_key,close_ts,now_ts,payload):from src.polymarket_research.riskless_protocol_v2_expansion import emit_special_v2_box_cand_impl as a;return self._bridge_call(a,box_type=box_type,sleeve_source=sleeve_source,asset=asset,dedupe_key=dedupe_key,close_ts=close_ts,now_ts=now_ts,payload=payload)
 def emit_live_negrisk_convert_candidate(self,*,sleeve_source,spec,dedupe_key,arb_hit,books_by_token,now_ts,fee_bips=0):from src.polymarket_research.riskless_protocol_v2_expansion import emit_negrisk_convert_cand_impl as a;return self._bridge_call(a,sleeve_source=sleeve_source,spec=spec,dedupe_key=dedupe_key,arb_hit=arb_hit,books_by_token=books_by_token,now_ts=now_ts,fee_bips=fee_bips)
 def emit_live_single_leg_maker_lock_candidate(d,*,sleeve_source,asset,dedupe_key,pair_dedupe_key,token_id,opp_token_id,market_id,condition_id,side_label,display_label,bk_win,bk_opp,neg_risk,close_ts,now_ts,min_resting_bid=.94,max_resting_bid=.994,min_maker_edge=.006,max_opp_bid=.008,hold_to_maturity=True,p_model=1.,target_bid_px=None,maker_rebate_ps=.0,event_id=""):from src.polymarket_research.riskless_protocol_v2_expansion import emit_single_leg_maker_lock_cand_impl as a;b=float((bk_win.get("_s2_meta")or{}).get("leg_a_fee_rate",.0)or.0)if Z0(bk_win,Mapping)else.0;c=(d._enrich_single_leg_book_meta(bk_win,market_id=market_id,fee_rate=b,close_ts=close_ts,now_ts=now_ts,max_ask_cap=max_resting_bid)if Z0(bk_win,dict)else bk_win);return d._bridge_call(a,sleeve_source=sleeve_source,asset=asset,dedupe_key=dedupe_key,pair_dedupe_key=pair_dedupe_key,token_id=token_id,opp_token_id=opp_token_id,market_id=market_id,condition_id=condition_id,side_label=side_label,display_label=display_label,bk_win=c,bk_opp=bk_opp,neg_risk=neg_risk,close_ts=close_ts,now_ts=now_ts,min_resting_bid=min_resting_bid,max_resting_bid=max_resting_bid,min_maker_edge=min_maker_edge,max_opp_bid=max_opp_bid,hold_to_maturity=hold_to_maturity,p_model=p_model,target_bid_px=target_bid_px,maker_rebate_ps=maker_rebate_ps,extract_best_bid_fn=extract_best_bid,event_id=event_id)
 def emit_live_maker_anchor_box_candidate(self,*,sleeve_source,box_type,asset,dedupe_key,regime,pair_horizons,leg_a,leg_b,anchor_is_a,queue_front,anchor_bid_px,hedge_limit_px,avail_a_shares,avail_b_shares,close_ts,now_ts,k_low=1e2,k_high=1e2,corridor_bps=.0,posted_spot=.0):from src.polymarket_research.riskless_protocol_v2_expansion import emit_maker_anchor_box_cand_impl as a;return self._bridge_call(a,sleeve_source=sleeve_source,box_type=box_type,asset=asset,dedupe_key=dedupe_key,regime=regime,pair_horizons=pair_horizons,leg_a=leg_a,leg_b=leg_b,anchor_is_a=anchor_is_a,queue_front=queue_front,anchor_bid_px=anchor_bid_px,hedge_limit_px=hedge_limit_px,avail_a_shares=avail_a_shares,avail_b_shares=avail_b_shares,close_ts=close_ts,now_ts=now_ts,k_low=k_low,k_high=k_high,corridor_bps=corridor_bps,posted_spot=posted_spot,crypto_fee_rate=CRYPTO_FEE_RATE,project_root=PROJECT_ROOT)
 def _latest_spot_px(a,asset):
  b=a.usd_spot_hist.get(asset)
  if b and len(b)>0 and(time.time()-float(b[-1][0]))<=10. and float(b[-1][1])>.0:return float(b[-1][1])
  return float(a.spots.get(asset)or.0)
 def post_maker_anchor_candidate(e,m15,m5,dom_info,bk_a,bk_b,now_ts,*,live_emit_only=False):
  if is_shadow_sleeve_quarantined("D1_MAKER_ANCHOR_BOX"):return False
  R=m5.end_ts-now_ts;J=880. if str(m5.horizon)=="15m"else 295.
  if not(65.<=R<=J):return False
  k=e.get_return_bps(m15.asset,5.)
  if abs(k)>4.5:return False
  if(now_ts-float(e._last_any_shock_ts_by_asset.get(m15.asset,.0)or.0))<4.:return False
  w=f"D1_MKR_{m15.asset}_{m15.market_id}_{m5.market_id}"
  if not live_emit_only and(w in e.entered_keys or w in e.pending_maker_anchors or w in e.inflight_keys):return False
  y,A=dom_info["leg_a"],dom_info["leg_b"];ab=sorted([(float(b["price"]),float(b["size"]))for b in(bk_a.get("bids")or[])if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0]);ac=sorted([(float(b["price"]),float(b["size"]))for b in(bk_b.get("bids")or[])if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0]);r=sorted([(float(a["price"]),float(a["size"]))for a in(bk_a.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]);s=sorted([(float(a["price"]),float(a["size"]))for a in(bk_b.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0])
  if not r or not s or not ab or not ac:return False
  V,X=ab[0];W,Y=ac[0];l,aq=r[0];m,ar=s[0];au,av=round(l-V,4),round(m-W,4);al=(X-aq)/max(1e-9,X+aq);am=(Y-ar)/max(1e-9,Y+ar);o=float(EMPIRICAL_BOX_ASSET_CAPS_USD.get(m15.asset,40.));E=min(float(BANKROLL_TICKETS["T100"]["D1_MAKER_ANCHOR_BOX"]),o);j=max(5.,math.floor(E/.985));F=max(5.,math.floor(min(float(BANKROLL_TICKETS["T1000"]["D1_MAKER_ANCHOR_BOX"]),o)/.985))
  def q(p):p=round(float(p),4);return(math.floor((p+1e-9)*1e2)/1e2)if(.04+1e-9<p<.96-1e-9)else(math.floor((p+1e-9)*1e3)/1e3)
  i=[]
  for c in(True,False):
   v=V if c else W;ah=X if c else Y;u=l if c else m;at=au if c else av;Q=al if c else am;aj=y if c else A;t=s if c else r;P=A if c else y
   if not(.03<=u<=.999)or Q<-.35:continue
   G=str(aj.get("side")or"UP").upper()
   if(G=="UP"and k<-2.2)or(G=="DOWN"and k>2.2):continue
   ae=.001 if(v>=.96 or v<.04)else.01;ap=.001 if(u>.96 or u<=.04)else.01;L=q(v+ae);ak=q(u-ap)
   if L<=ak+1e-9 and L>v+1e-9:H=min(L,ak);g=True
   elif at>=.01-1e-9 and.15<=u<=.85 and Q>=-.15 and ah>=15.:H=q(v);g=False
   else:continue
   S=sum(sz for px,sz in t if px<=t[0][0]+.01)
   if S<max(15.,2.5*j):continue
   K=t[0][0];ai=float(P["fee_rate"])*((K*(1.-K))**float(P.get("fee_exponent",1.)));h=K+ai;d=min(H,q(.988-h));O=round(v-(ae if g else.0),3)
   if d<O or d<=.02 or d>=u:continue
   I=round(d+h,4);B=.86 if(e._strike_is_rest_verified(m15)and e._strike_is_rest_verified(m5))else.9
   if B<=I<=.988:i.append((I-(5e-4 if g else.0),c,g,d,round(h,4),j))
  if not i:
   if(not e.single_scan and al>=-.15 and am>=-.15 and e._strike_is_rest_verified(m15)and e._strike_is_rest_verified(m5)):
    from src.polymarket_research.riskless_machine_gun_engine import evaluate_d1_maker_rebate_anchor as n,read_shm_spot_age_ms as M;an=e.usd_spot_hist.get(m15.asset);U=M(m15.asset,now_ts,max(.0,(now_ts-float(an[-1][0]))*1e3)if(an and len(an)>0)else 999.);Z=sum(sz for px,sz in r if px<=l+.01);aa=sum(sz for px,sz in s if px<=m+.01)
    for f in(True,False):
     ad=n(anchor_bid_px=V if f else W,anchor_ask_px=l if f else m,hedge_ask_px=m if f else l,hedge_avail_shares=aa if f else Z,req_shares=j,fee_rate=float((A if f else y).get("fee_rate",CRYPTO_FEE_RATE)),fee_exponent=float((A if f else y).get("fee_exponent",1.)),spot_age_ms=U)
     if ad.get("eligible"):T=e.emit_live_maker_anchor_box_candidate(sleeve_source="D1_REBATE_MACHINE_GUN",box_type="DOMINANCE_MAKER_ANCHOR",asset=m15.asset,dedupe_key=f"D1_REBMG_{m15.asset}_{m15.market_id}_{m5.market_id}",regime=str(dom_info["regime"]),pair_horizons=f"{m15.horizon}_{m5.horizon}",leg_a=y,leg_b=A,anchor_is_a=f,queue_front=True,anchor_bid_px=float(ad["anchor_bid_px"]),hedge_limit_px=float(m if f else l),avail_a_shares=Z,avail_b_shares=aa,close_ts=float(m5.end_ts),now_ts=now_ts,k_low=float(dom_info["k_low"]),k_high=float(dom_info["k_high"]),corridor_bps=float(dom_info["corridor_bps"]),posted_spot=e._latest_spot_px(m15.asset));return T if live_emit_only else False
   return False
  i.sort(key=lambda z:z[0]);_,c,g,d,h,ao=i[0];D=e._latest_spot_px(m15.asset)
  if not live_emit_only:e.pending_maker_anchors[w]={"dedupe_key":w,"asset":m15.asset,"m15":m15,"m5":m5,"dom_info":dom_info,"anchor_is_a":c,"queue_front":g,"bid_px":d,"pair_est":round(d+h,4),"req_shares_t100":ao,"req_shares_t1000":F,"posted_ts":now_ts,"posted_spot":D}
  af=sum(sz for px,sz in r if px<=l+.01);ag=sum(sz for px,sz in s if px<=m+.01);N=m if c else l;C=False
  if e._strike_is_rest_verified(m15)and e._strike_is_rest_verified(m5):C=e.emit_live_maker_anchor_box_candidate(sleeve_source="D1_MAKER_ANCHOR_BOX",box_type="DOMINANCE_MAKER_ANCHOR",asset=m15.asset,dedupe_key=w,regime=str(dom_info["regime"]),pair_horizons=f"{m15.horizon}_{m5.horizon}",leg_a=y,leg_b=A,anchor_is_a=c,queue_front=g,anchor_bid_px=d,hedge_limit_px=N,avail_a_shares=af,avail_b_shares=ag,close_ts=float(m5.end_ts),now_ts=now_ts,k_low=float(dom_info["k_low"]),k_high=float(dom_info["k_high"]),corridor_bps=float(dom_info["corridor_bps"]),posted_spot=D)
  if live_emit_only:return C
  logger.info(f"[MAKER_ANCHOR_POST] {m15.asset} {dom_info['regime']} | Resting post_only=${d:.3f} (qf={g}) + hedge_eff=${h:.4f} = ${d+h:.4f} (TTE={R:.0f}s)");return True
 async def manage_pending_maker_anchors(f,now_ts=None):
  if not f.pending_maker_anchors:return
  aa=float(now_ts if now_ts is not None else time.time());v=[]
  for st in f.pending_maker_anchors.values():di=st["dom_info"];v.extend([str(di["leg_a"]["token_id"]),str(di["leg_b"]["token_id"])])
  al=await f.fetch_books_batch(v,timeout=2.5)
  for G,st in list(f.pending_maker_anchors.items()):
   x=st["m15"];m5=st["m5"];di=st["dom_info"];A,B=di["leg_a"],di["leg_b"];I=bool(st["anchor_is_a"]);X=bool(st.get("queue_front",True));d=A if I else B;k=B if I else A;w=al.get(str(d["token_id"]));O=al.get(str(k["token_id"]));b=float(st["bid_px"]);ad=aa-float(st["posted_ts"]);ag=m5.end_ts-aa;J=(w or{}).get("asks")or[];q=min((float(a["price"])for a in J if float(a.get("size",0))>0),default=1.);R=w is not None and ad>=.35 and q<=b
   if R:
    f.pending_maker_anchors.pop(G,None);f.entered_keys.add(G);i=sorted([(float(a["price"]),float(a["size"]))for a in((O or{}).get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]);e=i[0][0]if i else 1.;l=sum(sz for px,sz in i if px<=e+.01)if i else.0;T=float(k["fee_rate"])*((e*(1.-e))**float(k.get("fee_exponent",1.)))if e<1. else.0;c=round(b+e+T,4);u=float(EMPIRICAL_BOX_ASSET_CAPS_USD.get(x.asset,1e2));U="4h"in(str(x.horizon).lower(),str(m5.horizon).lower())
    if O is not None and i and l>=5. and.9<=c<=.995:
     C={};r={};g=.0
     for p,Z in BANKROLL_TICKETS.items():
      sh=max(5.,min(l,math.floor(min(Z["D1_MAKER_ANCHOR_BOX"],u)/c)));ao=round(sh*T,4);ai=round(sh*(b+e),2);C[p]={"filled":True,"vwap":round(b+e,4),"eff_px":c,"spent_usd":ai,"fee_usd":ao,"shares":sh,"l1_usd":round(l*c,2)};dr=compute_d1_maker_anchor_drag_haircut(shares=sh,pair_eff=c,bid_anc=b,hdg_px=e,hdg_avail_shares=l,fee_rate_anc=float(d.get("fee_rate",CRYPTO_FEE_RATE)),fee_exponent_anc=float(d.get("fee_exponent",1.)),queue_front=X,is_4h_mixed=U);r[p]=float(dr["legging_drag_usd"])
      if p=="T1000":g=float(dr["maker_rebate_20pct_est_usd"])
     D,_=extract_best_bid((al.get(str(A["token_id"]))or{}).get("bids")or[]);E,_=extract_best_bid((al.get(str(B["token_id"]))or{}).get("bids")or[]);m=("D1_4H_DOMINANCE_BOX"if(U and not is_shadow_sleeve_quarantined("D1_4H_DOMINANCE_BOX"))else"D1_MAKER_ANCHOR_BOX");ac=f"{m}_{int(aa)}_{m5.market_id[-6:]}";ap={"position_id":ac,"dedupe_key":G,"sleeve":m,"asset_or_city":x.asset,"title":f"{x.asset} {di['regime']} [0%-Fee Maker Anchor @ ${b:.3f}]","side":f"{A['label']}+{B['label']}","token_id":f"{A['token_id']}|{B['token_id']}","fee_rate":float(k["fee_rate"]),"entry_ts":aa,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":m5.end_ts,"p_model_entry":1.,"entry_eff_px_t1000":c,"entry_vwap_t1000":round(b+e,4),"realized_edge_t1000":round(1.-c,4),"entry_best_bid":round(D+E,4),"last_bid":round(D+E,4),"maker_tp_px":None,"tier_fills":C,"extra":{"is_dominance_box":True,"is_maker_anchor_box":True,"queue_front":X,"legging_drag_usd_by_tier":r,"maker_rebate_20pct_est_t1000_usd":g,"regime":di["regime"],"k_low":di["k_low"],"k_high":di["k_high"],"corridor_bps":di["corridor_bps"],"m15_horizon":x.horizon,"m15_market_id":x.market_id,"m15_start_iso":x.start_iso,"m15_end_iso":x.end_iso,"m5_horizon":m5.horizon,"m5_market_id":m5.market_id,"leg_a":A,"leg_b":B},"status":"OPEN"};f.open_positions[ac]=ap;f._append_ledger({"event":"SHADOW_ENTRY",**ap});logger.info(f"[ENTRY:D1_MAKER_ANCHOR_BOX] {ap['title']} -> Hedged @ net=${c:.4f}!")
    else:
     o,_=extract_best_bid((w or{}).get("bids")or[])
     if o<=.0:o=max(.01,b-.03)
     ah=float(d["fee_rate"])*((o*(1.-o))**float(d.get("fee_exponent",1.)));V=max(.0,o-ah);am={};ae={};af=max(.9,float(st.get("pair_est")or.985))
     for p,Z in BANKROLL_TICKETS.items():aj=max(5.,float(math.floor(min(Z["D1_MAKER_ANCHOR_BOX"],u)/af)));aq=round(aj*b,2);am[p]={"filled":True,"vwap":b,"eff_px":b,"spent_usd":aq,"fee_usd":.0,"shares":aj};ae[p]=round(aj*V-aq,2)
     W={"position_id":f"D1_MKR_SCRATCH_{int(aa)}_{m5.market_id[-6:]}","dedupe_key":G,"sleeve":"D1_MAKER_ANCHOR_BOX","asset_or_city":x.asset,"title":f"{x.asset} {di['regime']} [Maker Anchor Unhedged Scratch]","side":f"{d['label']}_SCRATCH","token_id":str(d["token_id"]),"fee_rate":.0,"entry_ts":st["posted_ts"],"entry_utc":datetime.fromtimestamp(st["posted_ts"],tz=timezone.utc).isoformat(),"close_ts":m5.end_ts,"closed_ts":aa,"closed_utc":datetime.now(timezone.utc).isoformat(),"p_model_entry":.5,"entry_eff_px_t1000":b,"entry_vwap_t1000":b,"net_payout_per_share":round(V,4),"tier_fills":am,"tier_pnls_usd":ae,"legging_adjusted_tier_pnls_usd":dict(ae),"won":ae.get("T1000",.0)>0,"status":"MAKER_ANCHOR_UNHEDGED_SCRATCH"};f.closed_positions.append(W);f._append_ledger({"event":"SHADOW_CLOSE",**W})
    continue
   h=sorted([(float(a["price"]),float(a["size"]))for a in((O or{}).get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]);j=h[0][0]if h else 1.;L=sum(sz for px,sz in h if px<=j+.01)if h else.0;Y=float(k["fee_rate"])*((j*(1.-j))**float(k.get("fee_exponent",1.)))if j<1. else.0;S=float(st.get("req_shares_t100")or st.get("req_shares_t1000")or 15.);y=(L<max(12.,2.*S))or((b+j+Y)>.993);F=.0
   if w is not None:
    _,N=extract_best_bid(w.get("bids")or[]);M=sum(float(a.get("size",0))for a in J if abs(float(a.get("price",0))-q)<1e-6)
    if(N+M)>.0:F=(N-M)/(N+M)
   s=float(st.get("posted_spot")or.0);K=f._latest_spot_px(x.asset);n=((K-s)/s*1e4)if(s>.0 and K>.0)else.0;z=f.get_return_bps(x.asset,5.);Q=str(d.get("side")or"UP").upper();t=2.5 if x.asset in("BTC","ETH")else 4.5;P=((min(n,z)<-t)if Q=="UP"else(max(n,z)>t));H=(aa-float(f._last_any_shock_ts_by_asset.get(x.asset,.0)or.0))<4.
   if(ag<=45. or ad>=(12. if f.single_scan else 90.)or P or abs(z)>8. or F<-.35 or H or y):f.pending_maker_anchors.pop(G,None)
 def post_zero_fee_maker_anchor_box(t,source_tag,asset,d_key,leg_a,leg_b,bk_a,bk_b,close_ts,title,now_ts,prefetched_books=None,*,live_emit_only=False):
  if is_shadow_sleeve_quarantined("ZF_INTRADAY_MAKER_BOX"):return False
  s=float(close_ts-now_ts);e=source_tag in{"CAL1_LADDER","NEGRISK_NO_PAIR","AFF1_DEADBALL","SP3_CORRIDOR"};y=259200. if source_tag in{"CAL1_LADDER","NEGRISK_NO_PAIR"}else 64800.
  if not(65.<=s<=y):return False
  ac=t.__dict__.setdefault("_zf_maker_cooldown_until",{})
  if not live_emit_only and(d_key in t.entered_keys or d_key in t.pending_zero_fee_maker_anchors or float(ac.get(d_key,.0)or.0)>now_ts):return False
  if float(leg_a.get("fee_rate",.0))>.0 or float(leg_b.get("fee_rate",.0))>.0:return False
  if prefetched_books:
   Y=str(leg_a.get("opp_token_id")or"");Z=str(leg_b.get("opp_token_id")or"")
   if Y in prefetched_books and Z in prefetched_books:
    aa,_=extract_best_bid((prefetched_books[Y]or{}).get("bids")or[]);ab,_=extract_best_bid((prefetched_books[Z]or{}).get("bids")or[]);K,_=t._best_ask_sz(bk_a);M,_=t._best_ask_sz(bk_b)
    if((K>.0 and aa>.0 and(K+aa)>1.015)or(M>.0 and ab>.0 and(M+ab)>1.015)or(aa+ab)>1.16):return False
  H=sorted([(float(b["price"]),float(b["size"]))for b in(bk_a.get("bids")or[])if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0]);I=sorted([(float(b["price"]),float(b["size"]))for b in(bk_b.get("bids")or[])if float(b.get("price",0))>0 and float(b.get("size",0))>0],key=lambda x:-x[0]);o=sorted([(float(a["price"]),float(a["size"]))for a in(bk_a.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]);q=sorted([(float(a["price"]),float(a["size"]))for a in(bk_b.get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0])
  if not o or not q or not H or not I:return False
  V,F=H[0];W,G=I[0];Q,S=o[0];R,T=q[0];ae=(F-S)/max(1e-9,F+S);af=(G-T)/max(1e-9,G+T);n=max(6.,math.floor(float(BANKROLL_TICKETS["T100"]["ZF_INTRADAY_MAKER_BOX"])/.988));v=max(6.,math.floor(float(BANKROLL_TICKETS["T1000"]["ZF_INTRADAY_MAKER_BOX"])/.988))
  def f(p):p=round(float(p),4);return(math.floor((p+1e-9)*1e2)/1e2)if(.04+1e-9<p<.96-1e-9)else(math.floor((p+1e-9)*1e3)/1e3)
  h=.992 if source_tag=="SP1_NBA"else(.985 if s>3600. else.988);k=[]
  for c in(True,False):
   j=V if c else W;P=F if c else G;l=Q if c else R;D=ae if c else af;U=W if c else V;w=q if c else o;i=w[0][0]
   if not(.02<=l<=.999)or not(.001<=i<=.985)or D<-.25:continue
   if U>.0 and i>.04 and(i-U)>.05:continue
   L=.001 if(j>=.96 or j<.04)else.01;ad=.001 if(l>.96 or l<=.04)else.01;B=f(j+L);X=f(l-ad);E=sum(sz for px,sz in w if px<=i+.01);u=4. if e else 2.5
   if E<max(24. if e else 18.,u*n):continue
   r=True
   if B<=X+1e-9 and B>j+1e-9:d=min(B,X,f(h-i));r=d>j+1e-9
   elif(l-j)>=.01-1e-9 and.15<=l<=.88 and D>=-.15 and P>=15.:r=False;d=min(f(j),f(h-i))
   else:continue
   if d<round(j-L,3)or d<=.015 or d>=l:continue
   g=round(d+i,4)
   if.86<=g<=h:k.append((g,c,round(d,4),round(i,4),r))
  if not k:return False
  k.sort(key=lambda z:(z[0],0 if z[4]else 1));g,c,A,J,m=k[0]
  if not live_emit_only:t.pending_zero_fee_maker_anchors[d_key]={"sleeve":"ZF_INTRADAY_MAKER_BOX","source_tag":source_tag,"dedupe_key":d_key,"asset":asset,"title":title,"leg_a":leg_a,"leg_b":leg_b,"anchor_is_a":c,"bid_px":A,"pair_est":g,"queue_front":m,"req_shares_t100":n,"req_shares_t1000":v,"close_ts":close_ts,"posted_ts":now_ts}
  N=sum(sz for px,sz in o if px<=Q+.01);O=sum(sz for px,sz in q if px<=R+.01);C=t.emit_live_maker_anchor_box_candidate(sleeve_source="ZF_INTRADAY_MAKER_BOX",box_type="ZERO_FEE_MAKER_ANCHOR",asset=asset,dedupe_key=d_key,regime=f"ZF_{source_tag}",pair_horizons=f"zf_{source_tag.lower()}",leg_a=leg_a,leg_b=leg_b,anchor_is_a=c,queue_front=m,anchor_bid_px=A,hedge_limit_px=J,avail_a_shares=N,avail_b_shares=O,close_ts=float(close_ts),now_ts=now_ts,k_low=float(leg_a.get("strike")or 1e2),k_high=float(leg_b.get("strike")or 1e2))
  if live_emit_only:return C
  logger.info(f"[ZF_INTRADAY_MAKER_POST:{source_tag}] {title} | bid=${A:.3f} + hdg=${J:.3f} = ${g:.4f} (TTE={s/3600.:.2f}h)");return True
 async def manage_pending_zero_fee_maker_anchors(e,now_ts=None):
  if not e.pending_zero_fee_maker_anchors:return
  J=float(now_ts if now_ts is not None else time.time());M=e.__dict__.setdefault("_zf_maker_cooldown_until",{});Z=[t for st in e.pending_zero_fee_maker_anchors.values()for t in(str(st["leg_a"]["token_id"]),str(st["leg_b"]["token_id"]))];R=await e.fetch_books_batch(Z,timeout=3.)
  for i,st in list(e.pending_zero_fee_maker_anchors.items()):
   W,X=st["leg_a"],st["leg_b"];v=bool(st["anchor_is_a"]);u=W if v else X;O=X if v else W;n=R.get(str(u["token_id"]));r=R.get(str(O["token_id"]));c=float(st["bid_px"]);C=J-float(st["posted_ts"]);H=float(st["close_ts"])-J;w=(n or{}).get("asks")or[];m=min((float(a["price"])for a in w if float(a.get("size",0))>0),default=1.)
   if n is not None and C>=.4 and m<=c:
    e.pending_zero_fee_maker_anchors.pop(i,None);e.entered_keys.add(i);g=sorted([(float(a["price"]),float(a["size"]))for a in((r or{}).get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]);B=g[0][0]if g else 1.;h=sum(sz for px,sz in g if px<=B+.01)if g else.0;b=round(c+B,4)
    if r is not None and g and h>=5. and.9<=b<=.993:
     P={};E={}
     for o,L in BANKROLL_TICKETS.items():sh=max(5.,min(h,math.floor(L["ZF_INTRADAY_MAKER_BOX"]/b)));P[o]={"filled":True,"vwap":b,"eff_px":b,"spent_usd":round(sh*b,2),"fee_usd":.0,"shares":sh,"l1_usd":round(h*b,2)};Y=compute_d1_maker_anchor_drag_haircut(shares=sh,pair_eff=b,bid_anc=c,hdg_px=B,hdg_avail_shares=h,fee_rate_anc=.0,fee_exponent_anc=1.,queue_front=bool(st.get("queue_front",True)),is_4h_mixed=False);E[o]=float(Y["legging_drag_usd"])
     S,_=extract_best_bid((R.get(str(W["token_id"]))or{}).get("bids")or[]);T,_=extract_best_bid((R.get(str(X["token_id"]))or{}).get("bids")or[]);ab=f"ZF_INTRADAY_MKR_{int(J)}_{i[-8:]}";V={"position_id":ab,"dedupe_key":i,"sleeve":"ZF_INTRADAY_MAKER_BOX","asset_or_city":st["asset"],"title":f"{st['title']} [ZF Intraday Maker @ ${c:.3f}]","side":f"{W['label']}+{X['label']}","token_id":f"{W['token_id']}|{X['token_id']}","fee_rate":.0,"entry_ts":J,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":st["close_ts"],"p_model_entry":1.,"entry_eff_px_t1000":b,"entry_vwap_t1000":b,"realized_edge_t1000":round(1.-b,4),"entry_best_bid":round(S+T,4),"last_bid":round(S+T,4),"maker_tp_px":None,"tier_fills":P,"extra":{"is_two_leg_box":True,"is_maker_anchor_box":True,"legging_drag_usd_by_tier":E,"source_tag":st["source_tag"],"leg_a":W,"leg_b":X},"status":"OPEN"};e.open_positions[ab]=V;e._append_ledger({"event":"SHADOW_ENTRY",**V});logger.info(f"[ENTRY:ZF_INTRADAY_MAKER_BOX] {V['title']} -> Hedged @ ${b:.4f}!")
    else:
     I,_=extract_best_bid((n or{}).get("bids")or[]);F=I if I>0 else max(.01,c-.03);U,N={},{};y=max(.9,float(st.get("pair_est")or.986))
     for o,L in BANKROLL_TICKETS.items():Q=max(5.,float(math.floor(L["ZF_INTRADAY_MAKER_BOX"]/y)));aa=round(Q*c,2);U[o]={"filled":True,"vwap":c,"eff_px":c,"spent_usd":aa,"fee_usd":.0,"shares":Q};N[o]=round(Q*F-aa,2)
     G={"position_id":f"ZF_MKR_SCRATCH_{int(J)}_{i[-8:]}","dedupe_key":i,"sleeve":"ZF_INTRADAY_MAKER_BOX","asset_or_city":st["asset"],"title":f"{st['title']} [ZF Intraday Maker Scratch]","side":f"{u['label']}_SCRATCH","token_id":str(u["token_id"]),"fee_rate":.0,"entry_ts":st["posted_ts"],"entry_utc":datetime.fromtimestamp(st["posted_ts"],tz=timezone.utc).isoformat(),"close_ts":st["close_ts"],"closed_ts":J,"closed_utc":datetime.now(timezone.utc).isoformat(),"p_model_entry":.5,"entry_eff_px_t1000":c,"entry_vwap_t1000":c,"net_payout_per_share":round(F,4),"tier_fills":U,"tier_pnls_usd":N,"legging_adjusted_tier_pnls_usd":dict(N),"won":N.get("T1000",.0)>0,"status":"MAKER_ANCHOR_UNHEDGED_SCRATCH"};e.closed_positions.append(G);e._append_ledger({"event":"SHADOW_CLOSE",**G})
    continue
   f=sorted([(float(a["price"]),float(a["size"]))for a in((r or{}).get("asks")or[])if float(a.get("price",0))>0 and float(a.get("size",0))>0]);p=f[0][0]if f else 1.;x=sum(sz for px,sz in f if px<=p+.01)if f else.0;q=float(st.get("req_shares_t100")or 18.);j,A=extract_best_bid((n or{}).get("bids")or[]);z=sum(float(a.get("size",0))for a in w if abs(float(a.get("price",0))-m)<1e-6);K=((A-z)/(A+z))if(A+z)>.0 else.0;d=.993 if st.get("source_tag")=="SP1_NBA"else.991;from src.polymarket_research.synthetic_maker_quoter import evaluate_resting_synthetic_quote_tick as k;s=time.monotonic();D=k(posted_bid_px=c,posted_shares=q,anchor_book=n,hedge_book=r,hedge_fee_rate=.0,hedge_fee_exponent=1.,max_entry_box_cost_net=d-.002,max_keep_box_cost_net=d,min_keep_depth_mult=2.,rem_tte_sec=H,min_rem_tte_sec=60.,advance_since_mono=s-1.,now_mono=s,advance_debounce_sec=.5,repeg_count=int(st.get("_repeg_count",0)or 0),max_repegs=3);l=(H<=60. or K<-.3 or(j>.0 and j<c-.015)or x<max(12.,2.*q)or(c+p)>d or D["action"]=="CANCEL_ADVERSE")
   if(not l and D["action"]=="REPEG_FIFO1"and D.get("repeg_bid_px")is not None and int(st.get("_repeg_count",0)or 0)<3):st["bid_px"]=float(D["repeg_bid_px"]);st["pair_est"]=round(float(st["bid_px"])+p,4);st["queue_front"]=True;st["_repeg_count"]=int(st.get("_repeg_count",0)or 0)+1;st["_last_repeg_elapsed"]=C
   if l or C>=(15. if e.single_scan else 90.):
    e.pending_zero_fee_maker_anchors.pop(i,None)
    if l:M[i]=J+12.
    else:M.pop(i,None);e.last_tradfi_sports_scan_ts=min(float(e.last_tradfi_sports_scan_ts),J-16.)
 async def scan_same_oracle_dominance_boxes(a,opps_out,now_ts=None):
  y=float(now_ts if now_ts is not None else time.time())
  if a.pending_maker_anchors:await a.manage_pending_maker_anchors(y)
  m=int(math.ceil(y/9e2)*900);u=sum(1 for k in a.dominance_pairs if str(k).endswith(f"_{m}"));B=7. if u<len(DOMINANCE_ASSETS)else 12.;M=float(m)-y;N=math.ceil(y/3600.)*3600.-y;K=(a.is_in_same_oracle_overlap_window(y)if(a.single_scan or"fetch_json"in a.__dict__)else((5.<=M<=330.)or(5.<=N<=965.)))
  if K and(y-a.last_dominance_discovery_ts)>=B:a.last_dominance_discovery_ts=y;await a.discover_dominance_pairs(y)
  if now_ts is None:a.record_usd_spot_samples(time.time())
  t=[(m15,m5)for m15,m5 in list(a.dominance_pairs.values())if(10.<=(m5.end_ts-y)<=(9e2 if m5.horizon=="15m"else 3e2))and(y>=m5.start_ts+1.)]
  if t:
   async def C(m15,m5):
    r,T=await asyncio.gather(a.get_authoritative_open_strike(m15),a.get_authoritative_open_strike(m5))
    if r is None or T is None:return None
    k=float(MIN_CORRIDOR_BPS_BY_ASSET.get(m15.asset,3.));U=determine_dominance_legs(m15,r,m5,T,min_corridor_bps=k);return(m15,m5,U)if U is not None else None
   h=[r for r in await asyncio.gather(*(C(m15,m5)for m15,m5 in t))if r is not None]
   if h:
    w=[]
    for _,_,di in h:R,S=di["leg_a"],di["leg_b"];w.extend([str(R["token_id"]),str(S["token_id"]),str(R.get("opp_token_id")or""),str(S.get("opp_token_id")or"")])
    i=await a.fetch_books_batch(w,timeout=3.)
    for m15,m5,c in h:
     P=m5.end_ts-y;o,p=c["leg_a"],c["leg_b"];q=i.get(str(o["token_id"]));s=i.get(str(p["token_id"]))
     if not q or not s:continue
     b=None;e=float(now_ts)if now_ts is not None else time.time();O=f"{m15.horizon}_{m5.horizon}";a._record_d1_corridor_telemetry(O,m15,m5,c,q,s,e);J=m5.end_ts-e;l=a._strike_is_rest_verified(m15)and a._strike_is_rest_verified(m5);j=False;E=898. if m5.horizon=="15m"else 298.
     if l and 16.<=J<=E:
      Q=max(float(o["fee_rate"]),float(p["fee_rate"]))==.0;g=a._d1_live_max_box_cost(zero_fee=Q,rem_tte_sec=J);x=a.is_sleeve_grad8_ready("D1_QUIET_BOOK_BOX");n=max(g,.989)if x else g;z=a._walk_d1_live_clip_with_fallback(q,s,o,p,primary_budget_usd=a._resolve_d1_live_clip_budget_usd(m15.asset,is_4h_mixed=False),max_box_cost_net=n,is_4h_mixed=False)
      if z.get("filled"):
       f=a._passes_quiet_book_filter(m15.asset,q,s,z,e);D=n if(f and x)else g
       if float(z["box_cost_net"])<=D:
        b=await a._passes_complement_anti_box_check(o,p,prefetched_books=i)
        if not b:continue
        j=a.emit_live_d1_box_candidate(m15,m5,c,z,e,is_quiet_book=f,sleeve_source="D1_QUIET_BOOK_BOX"if f else"D1_SAME_ORACLE_DOMINANCE_BOX")
     A=walk_equal_shares_dominance_box(q.get("asks")or[],s.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["D1_SAME_ORACLE_DOMINANCE_BOX"],fee_rate_a=float(o["fee_rate"]),fee_rate_b=float(p["fee_rate"]),fee_exponent_a=float(o["fee_exponent"]),fee_exponent_b=float(p["fee_exponent"]),max_box_cost_net=1.032,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=.86 if l else.9);d=False
     if A.get("filled"):
      v=float(A["box_cost_net"]);L=round(1.-v,4)
      if v<=1.005:opps_out.append({"sleeve":"D1_SAME_ORACLE_DOMINANCE_BOX","market":f"{m15.asset} {c['regime']} (TTE={P:.0f}s, {c['corridor_bps']:.1f}bps)","ask_vwap":round(v,4),"p_model":1.,"net_edge":L,"l1_usd":A["l1_usd"]})
      if v<=.995:
       if b is None:b=await a._passes_complement_anti_box_check(o,p,prefetched_books=i)
       if not b:continue
       d=True;await a.open_shadow_dominance_box(m15.asset,m15,m5,c,prefetched_books=(q,s))
       if a._passes_quiet_book_filter(m15.asset,q,s,A,e):await a.open_shadow_dominance_box(m15.asset,m15,m5,c,prefetched_books=(q,s),sleeve_override="D1_QUIET_BOOK_BOX",max_box_cost_override=.992)
     if not d or not j:
      F,_=a._best_ask_sz(q);G,_=a._best_ask_sz(s);H,_=extract_best_bid(q.get("bids")or[]);I,_=extract_best_bid(s.get("bids")or[])
      if(F+G)<=1.02 or(H>.0 and I>.0 and min(H+G,F+I)<=1.005):
       if b is None:b=await a._passes_complement_anti_box_check(o,p,prefetched_books=i)
       if b:a.post_maker_anchor_candidate(m15,m5,c,q,s,e,live_emit_only=bool(d))
  await a._scan_4h_dominance_boxes(opps_out,now_ts)
 def _passes_quiet_book_filter(i,asset,bk_a,bk_b,w_scan,now_ts):
  if abs(i.get_return_bps(asset,5.))>4.5:return False
  if(now_ts-float(i._last_any_shock_ts_by_asset.get(asset,.0)or.0))<4.:return False
  from src.polymarket_research.riskless_protocol_v2_expansion import is_depth_verified_quiet_book as a;e,_=extract_best_bid(bk_a.get("bids")or[]);f,_=extract_best_bid(bk_b.get("bids")or[]);g=float((w_scan.get("leg_a_walk")or{}).get("best_ask")or 1.);h=float((w_scan.get("leg_b_walk")or{}).get("best_ask")or 1.)
  if e<=.0 or f<=.0:return False
  if(g-e)>.041 or(h-f)>.041:return False
  d=float(w_scan.get("shares")or 12.);c=max(5.,float(w_scan.get("net_paired_shares")or d))
  if not(a(bk_a,min_shares=c,max_spread=.041)and a(bk_b,min_shares=c,max_spread=.041)):return False
  b=min(float(w_scan.get("avail_a_shares")or.0),float(w_scan.get("avail_b_shares")or.0));return b>=1.5*d
 async def discover_4h_dominance_pairs(b,now_ts):
  for j,(i,_)in list(b.dominance_4h_pairs.items()):
   if i.end_ts<now_ts-6e2:b.dominance_4h_pairs.pop(j,None)
  for l,k in list(b.s4h_candles.items()):
   if k.end_ts<now_ts-6e2:b.s4h_candles.pop(l,None)
  from src.polymarket_research.riskless_protocol_v2_expansion import(compute_min_4h_boundary_rem_sec,resolve_active_4h_target_end_ts as d);a,g=d(now_ts)
  if g<8.:return
  f=8.<=g<=905.;e=datetime.fromtimestamp(now_ts-5.,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");h=g<=305.
  async def c(asset):
   N=DOMINANCE_SERIES_SLUGS[asset];y=N.get("4h")
   if not y:return
   B=f"{asset}_4h_{a}";M=f"{asset}_4h15m_{a}";P=f"{asset}_4h5m_{a}"
   if not f:
    if B in b.s4h_candles:return
    E=await b._fetch_series(y,3,4.,e);r=bool(b.single_scan or("fetch_json"in b.__dict__));t=False
    if Z0(E,list):
     for U in E:
      A=parse_twap_candle_event(U,asset,"4h")
      if A and(abs(A.end_ts-a)<=2. or 8.<=(A.end_ts-now_ts)<=14405.):L=int(round(A.end_ts));b.s4h_candles[f"{asset}_4h_{L}"]=A;t=True;break
    if not t and not r:
     O=build_deterministic_updown_event_slug(asset,"4h",a)
     if O:
      s=await b.fetch_json(f"{GAMMA_URL}/events?slug={O}",timeout=3.5)
      if Z0(s,list)and s:
       v=parse_twap_candle_event(s[0],asset,"4h")
       if v and abs(v.end_ts-a)<=2.:L=int(round(v.end_ts));b.s4h_candles[f"{asset}_4h_{L}"]=v
    return
   if M in b.dominance_4h_pairs and((not h)or P in b.dominance_4h_pairs):return
   J,D=await asyncio.gather(b._fetch_series(y,3,4.,e),b._fetch_series(N["15m"],3,4.,e));n=None;p=None;m=a;q=bool(b.single_scan or("fetch_json"in b.__dict__))
   if Z0(J,list):
    for U in J:
     Q=parse_twap_candle_event(U,asset,"4h")
     if Q and(abs(Q.end_ts-a)<=2. or 8.<=(Q.end_ts-now_ts)<=905.):n=Q;m=int(round(Q.end_ts));b.s4h_candles[f"{asset}_4h_{m}"]=Q;break
   if n is None and not q:
    T=build_deterministic_updown_event_slug(asset,"4h",a)
    if T:
     w=await b.fetch_json(f"{GAMMA_URL}/events?slug={T}",timeout=3.5)
     if Z0(w,list)and w:
      z=parse_twap_candle_event(w[0],asset,"4h")
      if z and abs(z.end_ts-a)<=2.:n=z;m=int(round(z.end_ts));b.s4h_candles[f"{asset}_4h_{m}"]=z
   M=f"{asset}_4h15m_{m}";P=f"{asset}_4h5m_{m}";F=(float(m)-now_ts)<=305.
   if Z0(D,list):
    for U in D:
     R=parse_twap_candle_event(U,asset,"15m")
     if R and abs(R.end_ts-m)<=2.:p=R;break
   if n and p is None and not q:
    C=build_deterministic_updown_event_slug(asset,"15m",m)
    if C:
     u=await b.fetch_json(f"{GAMMA_URL}/events?slug={C}",timeout=3.5)
     if Z0(u,list)and u:
      G=parse_twap_candle_event(u[0],asset,"15m")
      if G and abs(G.end_ts-m)<=2.:p=G
   if n and p and verify_same_oracle_pair(n,p):b.dominance_4h_pairs[M]=(n,p)
   if n and F and P not in b.dominance_4h_pairs:
    K=await b.fetch_json(f"{GAMMA_URL}/events?series_slug={N['5m']}&closed=false&end_date_min={e}&order=endDate&ascending=true&limit=3",timeout=4.);o=None
    if Z0(K,list):
     for U in K:
      S=parse_twap_candle_event(U,asset,"5m")
      if S and abs(S.end_ts-m)<=2. and verify_same_oracle_pair(n,S):o=S;break
    if o is None and not q:
     I=build_deterministic_updown_event_slug(asset,"5m",m)
     if I:
      x=await b.fetch_json(f"{GAMMA_URL}/events?slug={I}",timeout=3.5)
      if Z0(x,list)and x:
       H=parse_twap_candle_event(x[0],asset,"5m")
       if H and abs(H.end_ts-m)<=2. and verify_same_oracle_pair(n,H):o=H
    if o is not None:b.dominance_4h_pairs[P]=(n,o)
  await asyncio.gather(*(c(m)for m in DOMINANCE_ASSETS))
 async def _scan_4h_dominance_boxes(a,opps_out,now_ts=None):
  from src.polymarket_research.riskless_protocol_v2_expansion import compute_min_4h_boundary_rem_sec as u;h=float(now_ts if now_ts is not None else time.time());O=u(h);v=12. if(8.<=O<=905.)else 180.
  if O>=8. and(h-a.last_4h_discovery_ts)>=v:a.last_4h_discovery_ts=h;await a.discover_4h_dominance_pairs(h)
  for _,(N,b)in list(a.dominance_4h_pairs.items()):
   L=b.end_ts-h;K=895. if b.horizon=="15m"else 298.
   if not(10.<=L<=K)or h<b.start_ts+1.:continue
   U,V=await asyncio.gather(a.get_authoritative_open_strike(N),a.get_authoritative_open_strike(b))
   if U is None or V is None:continue
   G=float(MIN_CORRIDOR_BPS_BY_ASSET.get(N.asset,3.));e=determine_dominance_legs(N,U,b,V,min_corridor_bps=G)
   if e is None:continue
   j,k=e["leg_a"],e["leg_b"];z=await a.fetch_books_batch([str(j["token_id"]),str(k["token_id"]),str(j.get("opp_token_id")or""),str(k.get("opp_token_id")or"")],timeout=3.);p=z.get(str(j["token_id"]));q=z.get(str(k["token_id"]))
   if not p or not q:continue
   c=None;d=float(now_ts)if now_ts is not None else time.time();a._record_d1_corridor_telemetry(f"4h_{b.horizon}",N,b,e,p,q,d)
   if now_ts is None:a.record_usd_spot_samples(d)
   w=b.end_ts-d;f=a._strike_is_rest_verified(N)and a._strike_is_rest_verified(b);i=False
   if f and 18.<=w<=K:
    S=max(float(j["fee_rate"]),float(k["fee_rate"]))==.0;n=a._d1_live_max_box_cost(zero_fee=S,rem_tte_sec=w);r=a.is_sleeve_grad8_ready("D1_QUIET_BOOK_BOX");x=max(n,.989)if r else n;o=a._walk_d1_live_clip_with_fallback(p,q,j,k,primary_budget_usd=a._resolve_d1_live_clip_budget_usd(N.asset,is_4h_mixed=True),max_box_cost_net=x,is_4h_mixed=True)
    if o.get("filled"):
     m=a._passes_quiet_book_filter(N.asset,p,q,o,d);J=x if(m and r)else n
     if float(o["box_cost_net"])<=J:
      c=await a._passes_complement_anti_box_check(j,k,prefetched_books=z)
      if not c:continue
      i=a.emit_live_d1_box_candidate(N,b,e,o,d,is_quiet_book=m,sleeve_source="D1_QUIET_BOOK_BOX"if m else"D1_4H_DOMINANCE_BOX")
   s=walk_equal_shares_dominance_box(p.get("asks")or[],q.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["D1_4H_DOMINANCE_BOX"],fee_rate_a=float(j["fee_rate"]),fee_rate_b=float(k["fee_rate"]),fee_exponent_a=float(j["fee_exponent"]),fee_exponent_b=float(k["fee_exponent"]),max_box_cost_net=1.032,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=.86 if f else.9)
   if not s.get("filled"):s=walk_equal_shares_dominance_box(p.get("asks")or[],q.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T100"]["D1_4H_DOMINANCE_BOX"],fee_rate_a=float(j["fee_rate"]),fee_rate_b=float(k["fee_rate"]),fee_exponent_a=float(j["fee_exponent"]),fee_exponent_b=float(k["fee_exponent"]),max_box_cost_net=1.032,min_shares=8,min_box_notional_usd=7.5,min_box_cost_net=.86 if f else.9)
   g=False
   if s.get("filled"):
    y=float(s["box_cost_net"])
    if y<=1.005:opps_out.append({"sleeve":"D1_4H_DOMINANCE_BOX","market":f"{N.asset} {e['regime']} (TTE={L:.0f}s, {e['corridor_bps']:.1f}bps)","ask_vwap":round(y,4),"p_model":1.,"net_edge":round(1.-y,4),"l1_usd":s["l1_usd"]})
    if y<=.995:
     if c is None:c=await a._passes_complement_anti_box_check(j,k,prefetched_books=z)
     if not c:continue
     g=True;await a.open_shadow_dominance_box(N.asset,N,b,e,prefetched_books=(p,q),sleeve_override="D1_4H_DOMINANCE_BOX",max_box_cost_override=.995)
     if a._passes_quiet_book_filter(N.asset,p,q,s,d):await a.open_shadow_dominance_box(N.asset,N,b,e,prefetched_books=(p,q),sleeve_override="D1_QUIET_BOOK_BOX",max_box_cost_override=.992)
   if not g or not i:
    B,_=a._best_ask_sz(p);C,_=a._best_ask_sz(q);D,_=extract_best_bid(p.get("bids")or[]);E,_=extract_best_bid(q.get("bids")or[])
    if(B+C)<=1.02 or(D>.0 and E>.0 and min(D+C,B+E)<=1.005):
     if c is None:c=await a._passes_complement_anti_box_check(j,k,prefetched_books=z)
     if c:a.post_maker_anchor_candidate(N,b,e,p,q,d,live_emit_only=bool(g))
  for _,l in list(a.s4h_candles.items()):
   I=l.end_ts-h
   if not(180.<=I<=9e2)or h<l.start_ts+3600.:continue
   A=await a.get_authoritative_open_strike(l)
   if A is None or A<=.0:continue
   aa=read_shm_usd_anchor(l.asset,h,max_age_sec=3.);Y=a.usd_spot_hist.get(l.asset);H=aa.get("usd_spot")or(float(Y[-1][1])if Y and(h-float(Y[-1][0]))<=5. else a.spots.get(l.asset,.0))
   if not H or float(H)<=.0:continue
   F=float(H);t="UP"if F>A else"DOWN";M=a.get_return_bps(l.asset,30.)
   if(t=="UP"and M<-6.)or(t=="DOWN"and M>6.):continue
   R=evaluate_svi_digital_fair_value(l.asset,F,A,I,is_downward=False,now_ts=h);T=float(R["p_yes"]if t=="UP"else R["p_no"]);Z=abs(float(R.get("z_sigma")or.0))
   if Z<2.3 or T<.94:continue
   W=l.up_token if t=="UP"else l.down_token;X=await a.fetch_json(f"{CLOB_URL}/book?token_id={W}",timeout=2.5)
   if not X:continue
   w4=walk_l2_book_asks(X.get("asks")or[],BANKROLL_TICKETS["T1000"]["S4H_CHAINLINK_CONVERGENCE"],fee_rate=l.fee_rate,min_l1_usd=18.)
   if not w4.get("filled"):continue
   P=float(w4["eff_px"]);Q=T-P
   if.62<=P<=.89 and Q>=.03:opps_out.append({"sleeve":"S4H_CHAINLINK_CONVERGENCE","market":f"{l.asset} 4h {t} (TTE={I/60:.1f}m, z={Z:.2f})","ask_vwap":P,"p_model":round(T,4),"net_edge":round(Q,4),"l1_usd":w4["l1_usd"],"close_ts":l.end_ts})
   if.62<=P<=.89 and Q>=.045:await a.open_shadow_position(sleeve="S4H_CHAINLINK_CONVERGENCE",dedupe_key=f"S4H_{l.asset}_{l.market_id}",asset_or_city=l.asset,title=f"{l.title} [4h Chainlink Convergence]",side_label=t,token_id=W,fee_rate=l.fee_rate,p_model=T,close_ts=l.end_ts,extra={"market_id":l.market_id,"condition_id":l.condition_id,"horizon":"4h","start_iso":l.start_iso,"end_iso":l.end_iso,"open_price":A,"z_sigma":Z},tp_target_px=.96,prefetched_book=X)
 def poll_fresh_shock_triggers(a,now_ts=None,max_age_sec=4.5):
  if not SHOCK_TRIGGER_FILE.exists():return[]
  k=float(now_ts if now_ts is not None else time.time());j=[]
  try:
   e=SHOCK_TRIGGER_FILE.stat().st_size
   if e<a._shock_file_offset:a._shock_file_offset=0
   if e==a._shock_file_offset:return[]
   with open(SHOCK_TRIGGER_FILE,"r",encoding="utf-8",errors="ignore")as f:f.seek(a._shock_file_offset);g=f.read();a._shock_file_offset=f.tell()
   for i in g.splitlines():
    i=i.strip()
    if not i:continue
    try:b=json.loads(i)
    except Z5:continue
    m=str(b.get("shock_id")or b.get("event_id")or"")
    if not m or m in a._seen_shock_ids:continue
    a._seen_shock_ids.append(m)
    if str(b.get("shock_source")or"").upper()=="BOUNDARY_LOCK":continue
    c=str(b.get("asset")or"").upper()
    if c not in DOMINANCE_ASSETS:continue
    l=float(b.get("t0_unix")or.0)
    if l<=.0 or(k-l)>max_age_sec:continue
    d=float(b.get("spot_at_t0")or b.get("trigger_price")or.0)
    if d>.0:a.spots[c]=d;a.spot_hist.setdefault(c,collections.deque(maxlen=600)).append((k,d))
    h=b.get("chainlink_proxy_spot")or b.get("coinbase_spot")
    if h and float(h)>.0:a.usd_spot_hist.setdefault(c,collections.deque(maxlen=400)).append((k,float(h)));a.usd_direct_flags[c]=True
    if abs(float(b.get("shock_ofi")or.0))>=.55:a._last_any_shock_ts_by_asset[c]=k;j.append(b)
  except Z5:pass
  return j
 async def handle_shock_triggers(h,triggers,opps_out,now_ts=None):
  if not triggers:return
  v=float(now_ts if now_ts is not None else time.time())
  for I in triggers:
   K=str(I.get("asset")or"").upper()
   if K:h._last_any_shock_ts_by_asset[K]=v
  if h.pending_maker_orders:await h.manage_pending_maker_orders()
  if h.pending_maker_anchors:await h.manage_pending_maker_anchors(v)
  if os.getenv("PM_DISABLE_SHADOW_M4_CATCHUP","0")=="1"or is_shadow_sleeve_quarantined("M4_SHOCK_STRIKE_CATCHUP"):return
  for m in triggers:
   g=str(m.get("asset")or"").upper()
   if(v-h._last_m4_shock_ts_by_asset.get(g,.0))<6.:continue
   w=float(m.get("shock_ofi")or.0);x=float(m.get("shock_volume_100ms")or.0);p=7.5e5 if g in("BTC","ETH")else 2.5e5
   if abs(w)<.7 or x<p:continue
   G=float(h.spots.get(g)or m.get("spot_at_t0")or.0)
   if G<=.0:continue
   s=str(m.get("shock_direction")or"").upper()in("BUY","UP");d=[]
   for _,t in list(h.strike_ladders.items()):
    if not t or t[0].asset!=g:continue
    Q=t[0].end_ts-v
    if not(1800.<=Q<=86400.):continue
    for H in t:
     if abs(math.log(H.strike/G))>.035:continue
     j=evaluate_svi_digital_fair_value(g,G,H.strike,Q,is_downward=H.is_downward,now_ts=v)
     if H.is_downward:b="NO"if s else"YES"
     else:b="YES"if s else"NO"
     J=H.yes_token if b=="YES"else H.no_token;f=float(j["p_yes"]if b=="YES"else j["p_no"]);d.append((H,b,J,f,j))
   if not d:continue
   h._last_m4_shock_ts_by_asset[g]=v;await asyncio.sleep(.05);L=await asyncio.gather(*[h.fetch_json(f"{CLOB_URL}/book?token_id={c[2]}",timeout=2.5)for c in d]);i=None;a=None
   for(H,b,J,f,j),R in zip(d,L):
    if not R:continue
    l=walk_l2_book_asks(R.get("asks")or[],1e2,fee_rate=CRYPTO_FEE_RATE)
    if not l.get("filled"):continue
    D=float(l["vwap"]);o=float(l["eff_px"]);u=f-o;e,_=extract_best_bid(R.get("bids")or[]);k=float(l["best_ask"])
    if.2<=o<=.86 and u>=.035:opps_out.append({"sleeve":"M4_SHOCK_STRIKE_CATCHUP","market":f"{g} {H.question} ({b}) [ShockWakeup]","ask_vwap":o,"p_model":round(f,4),"net_edge":round(u,4),"l1_usd":l["l1_usd"]})
    if.22<=D<=.82 and.24<=o<=.84 and u>=.065:
     if i is None or u>i[0]:i=(u,H,b,J,f,j,R)
    elif e>.0 and(k-e)>=.02:
     y=round(min(e+.01,k-.01),4);n=f-y
     if.2<=y<=.8 and n>=.065:
      if a is None or n>a[0]:a=(n,H,b,J,f,j,R)
   if i is not None:_,q,z,M,B,E,O=i;await h.open_shadow_position(sleeve="M4_SHOCK_STRIKE_CATCHUP",dedupe_key=f"M4_{q.market_id}_{z}_{int(v//300)}",asset_or_city=g,title=q.question,side_label=z,token_id=M,fee_rate=CRYPTO_FEE_RATE,p_model=B,close_ts=q.end_ts,extra={"market_id":q.market_id,"condition_id":q.condition_id,"strike":q.strike,"is_downward":q.is_downward,"iv_annual":E["iv_annual"],"z_sigma":E["z_sigma"],"shock_id":m.get("shock_id"),"shock_ofi":m.get("shock_ofi"),"shock_vol_usd":m.get("shock_volume_100ms")},prefetched_book=O)
   elif a is not None:_,r,A,N,C,F,P=a;await h.post_shadow_maker_entry(sleeve="M4_SHOCK_STRIKE_CATCHUP",dedupe_key=f"M4MKR_{r.market_id}_{A}_{int(v//60)}",asset=g,title=r.question,side_label=A,token_id=N,p_model=C,close_ts=r.end_ts,extra={"execution_mode":"REACTIVE_POST_ONLY_3P5S","market_id":r.market_id,"condition_id":r.condition_id,"strike":r.strike,"is_downward":r.is_downward,"iv_annual":F["iv_annual"],"z_sigma":F["z_sigma"],"shock_id":m.get("shock_id")},prefetched_book=P,ttl_override_sec=3.5)
 @staticmethod
 def is_in_exact_twap_lock_window(now_ts):a=math.ceil(now_ts/3e2)*3e2;b=a-now_ts;return 4.<=b<=55.
 async def discover_active_twap_candles(c,now_ts=None):
  n=float(now_ts if now_ts is not None else time.time())
  for o,m in list(c.twap_candles.items()):
   if m.end_ts<n-3e2:c.twap_candles.pop(o,None)
  b=int(math.ceil(n/3e2)*300);k=float(b)-n;g=75. if(c.single_scan or"fetch_json"in c.__dict__)else 95.
  if not(3.5<=k<=g):return
  for _,(h,j)in c.dominance_pairs.items():
   if int(j.twap_lookback_sec)==60 and abs(j.end_ts-b)<=2.:c.twap_candles[f"{j.asset}_{j.horizon}_{b}"]=j
   if int(h.twap_lookback_sec)==60 and abs(h.end_ts-b)<=2.:c.twap_candles[f"{h.asset}_{h.horizon}_{b}"]=h
  for _,(l,p)in c.dominance_4h_pairs.items():
   if int(l.twap_lookback_sec)==60 and abs(l.end_ts-b)<=2.:c.twap_candles[f"{l.asset}_4h_{b}"]=l
  i=datetime.fromtimestamp(n-5.,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");e=(b%900)==0
  async def d(asset):
   r=DOMINANCE_SERIES_SLUGS[asset];w=f"{asset}_5m_{b}"
   if w not in c.twap_candles:
    q=await c._fetch_series(r["5m"],3,3.,i)
    if Z0(q,list):
     for v in q:
      t=parse_twap_candle_event(v,asset,"5m")
      if t and abs(t.end_ts-b)<=2.:c.twap_candles[w]=t;break
   if e:
    u=f"{asset}_15m_{b}"
    if u not in c.twap_candles:
     a=await c._fetch_series(r["15m"],3,3.,i)
     if Z0(a,list):
      for v in a:
       s=parse_twap_candle_event(v,asset,"15m")
       if s and abs(s.end_ts-b)<=2.:c.twap_candles[u]=s;break
  await asyncio.gather(*(d(a)for a in DOMINANCE_ASSETS))
  if not c.single_scan and k>=22.:
   f=[sp for sp in list(c.twap_candles.values())if abs(sp.end_ts-b)<=2. and f"{sp.asset}_{sp.horizon}_{int(sp.start_ts)}"not in c.chainlink_open_cache]
   if f:await asyncio.gather(*(c.get_authoritative_open_strike(sp)for sp in f))
 async def scan_exact_twap_locks(a,opps_out,now_ts=None):
  if not a.single_scan and is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK"):
   if a.twap_candles:a.twap_candles.clear()
   return
  G=a.__dict__.setdefault("_s2_scan_lock",asyncio.Lock())
  if G.locked():return
  async with G:
   D=float(now_ts if now_ts is not None else time.time());c=bool(a.single_scan or"fetch_json"in a.__dict__);z={}
   if not c:from src.polymarket_research.riskless_protocol_v2_expansion import hydrate_fast_s2_from_shm as A;z=A(a,D)
   C=math.ceil(D/3e2)*3e2-D;M=8. if C<=40. else 12.;r=(not c)and C<=40. and any(abs(sp.end_ts-math.ceil(D/3e2)*3e2)<=2. for sp in a.twap_candles.values())
   if not r and 3.5<=C<=(75. if c else 95.)and(D-a.last_twap_discovery_ts)>=M:a.last_twap_discovery_ts=D;await a.discover_active_twap_candles(D)
   p=os.getenv("PM_QUARANTINE_LOSING_SLEEVES","1")=="1";s=38.5 if p else 45.;m=8. if a.single_scan else 4.2;K=.975 if p else.965;L=2.65 if p else.0;l=[spec for _,spec in sorted(a.twap_candles.items(),key=lambda Y:({"BTC":0,"ETH":1,"SOL":2}.get(Z1(Y[1],"asset",""),9),Z1(Y[1],"end_ts",.0)))if int(spec.twap_lookback_sec)==60 and(m<=(spec.end_ts-D)<=s)and(D>=spec.start_ts+60.)]
   if not l:return
   O=await asyncio.gather(*(a.get_authoritative_open_strike(sp)for sp in l));k=[(sp,Y)for sp,Y in zip(l,O)if Y is not None and Y>.0]
   if not k:return
   H=[]
   for sp,_ in k:H.extend([sp.up_token,sp.down_token])
   i=({**z,**(await a.fetch_books_batch(H,timeout=1.5)or{})}if not c else{})
   for I,P in z.items():
    if Z0(i.get(I),dict)and"minimum_tick_size"not in i[I]and P.get("minimum_tick_size"):i[I]["minimum_tick_size"]=P["minimum_tick_size"]
   for spec,u in k:
    f=float(now_ts)if(a.single_scan and now_ts is not None)else time.time();g=spec.end_ts-f
    if not(m<=g<=s):continue
    S=(read_shm_usd_anchor(spec.asset,f,max_age_sec=2.5)if not(a.single_scan and a.usd_spot_hist.get(spec.asset))else{});e=Z1(a,"_chainlink_ws",None)if not a.single_scan else None;n=e.get_latest_spot(spec.asset,now_ts=f,max_age_sec=2.5)if e is not None else None;q=(e.get_latest_official_twap_60s(spec.asset,now_ts=f,max_age_sec=3.5)if(e is not None and Z2(e,"get_latest_official_twap_60s"))else None);j=a.usd_spot_hist.get(spec.asset);d=n or S.get("usd_spot")
    if(not d or float(d)<=.0)and j and(f-float(j[-1][0]))<=5.:d=float(j[-1][1])
    if(not d or float(d)<=.0)and a.usd_direct_flags.get(spec.asset,False):d=a.spots.get(spec.asset,.0)
    if not d or float(d)<=.0:continue
    w=float(d);E=bool(n is not None or S.get("source")in("shm_chainlink_proxy","shm_coinlink_usd","shm_coinbase_usd")or a.usd_direct_flags.get(spec.asset,False));R,_=get_wing_implied_vol(spec.asset,w,u,86400.);h=e.get_recent_samples(spec.asset,spec.end_ts-125.)if e is not None else[];F=sum(1 for Y,_ in h if Y>=(spec.end_ts-60.5))
    if len(h)<2 or(g<=55. and j and F<int(max(3.,(60.-g)*.72))):
     y={round(float(Z),1):float(Y)for Z,Y in(j or[])if Z>=(spec.end_ts-125.)}
     for W,V in h:y[round(float(W),1)]=float(V)
     h=sorted(y.items(),key=lambda x:x[0])
    if not c and 3.8<=g<=25. and a._strike_is_rest_verified(spec)and len(h)>=6:from src.polymarket_research.riskless_protocol_v2_expansion import maybe_emit_s2_live_locks as B;B(a,spec=spec,k_open=u,eval_now=f,rem_sec=g,samples=h,off_twap_60=q,bks_s2=i or{},logger_obj=logger)
    b=compute_exact_twap_lock_probability(asset=spec.asset,open_price=u,current_usd_spot=w,rem_seconds=g,now_ts=f,end_ts=spec.end_ts,spot_samples=h,shm_twap_60s=q or S.get("twap_60s"),iv_annual=R,usd_direct_feed=E,authoritative_chainlink_ws=bool(n is not None),min_rem_seconds=m)
    if not b.get("eligible")or float(b["p_lock"])<.94 or float(b.get("z_lock",.0))<L:continue
    o=str(b["side"]);T=spec.up_token if o=="UP"else spec.down_token;N=spec.down_token if o=="UP"else spec.up_token;X=i.get(T)if i else await a.fetch_json(f"{CLOB_URL}/book?token_id={T}",timeout=2.5)
    if not X:continue
    U=i.get(N)if i else None;J=walk_l2_book_asks(X.get("asks")or[],BANKROLL_TICKETS["T1000"]["S2_EXACT_TWAP_LOCK"],fee_rate=spec.fee_rate,min_l1_usd=15.)
    if not J.get("filled"):continue
    t=float(J["eff_px"]);v=float(b["p_lock"]);Q=v-t
    if.74<=t<=.955 and Q>=.015:opps_out.append({"sleeve":"S2_EXACT_TWAP_LOCK","market":f"{spec.asset} {spec.horizon} {o} (TTE={g:.0f}s, alpha={b['eff_alpha']:.2f}, z={b['z_lock']:.2f})","ask_vwap":t,"p_model":v,"net_edge":round(Q,4),"l1_usd":J["l1_usd"]})
    if v>=K and.76<=t<=.95 and Q>=.03:await a.open_shadow_position(sleeve="S2_EXACT_TWAP_LOCK",dedupe_key=f"S2_{spec.asset}_{spec.horizon}_{spec.market_id}",asset_or_city=spec.asset,title=f"{spec.title} [{spec.horizon} TWAP Lock]",side_label=o,token_id=T,fee_rate=spec.fee_rate,p_model=v,close_ts=spec.end_ts,extra={"market_id":spec.market_id,"condition_id":spec.condition_id,"horizon":spec.horizon,"start_iso":spec.start_iso,"end_iso":spec.end_iso,"open_price":u,"mu_twap":b["mu_twap"],"eff_alpha":b["eff_alpha"],"z_lock":b["z_lock"],"cushion_bps":b["cushion_bps"],"rem_seconds_at_entry":b["rem_seconds"]},tp_target_px=None,prefetched_book=X)
 async def discover_s5m_candles(c,now_ts):
  for l,k in list(c.s5m_candles.items()):
   if k.end_ts<now_ts-3e2:c.s5m_candles.pop(l,None)
  b=int(math.ceil(now_ts/3e2)*300);j=float(b)-now_ts
  if not(35.<=j<=185.):return
  a=("BTC","ETH","SOL")
  for _,(_,g)in c.dominance_pairs.items():
   if g.asset in a and abs(g.end_ts-b)<=2.:c.s5m_candles[f"{g.asset}_5m_{b}"]=g
  for n,e in c.twap_candles.items():
   if e.asset in a and e.horizon=="5m"and abs(e.end_ts-b)<=2.:c.s5m_candles[n]=e
  h=datetime.fromtimestamp(now_ts-5.,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
  for d in a:
   if d not in DOMINANCE_SERIES_SLUGS or"5m"not in DOMINANCE_SERIES_SLUGS[d]:continue
   o=f"{d}_5m_{b}"
   if o in c.s5m_candles:continue
   i=DOMINANCE_SERIES_SLUGS[d]["5m"];f=await c._fetch_series(i,3,3.5,h)
   if Z0(f,list):
    for p in f:
     m=parse_twap_candle_event(p,d,"5m")
     if m and abs(m.end_ts-b)<=2.:c.s5m_candles[o]=m;break
 async def scan_s5m_chainlink_sniper(b,opps_out,now_ts=None):
  if not b.single_scan and is_shadow_sleeve_quarantined("S5M_CHAINLINK_SNIPER"):
   if b.s5m_candles:b.s5m_candles.clear()
   return
  j=float(now_ts if now_ts is not None else time.time());t=math.ceil(j/3e2)*3e2-j
  if 40.<=t<=180. and(j-b.last_s5m_discovery_ts)>=20.:b.last_s5m_discovery_ts=j;await b.discover_s5m_candles(j)
  p=float(Z1(b,"_last_s5m_book_scan_ts",.0)or.0)
  if not b.single_scan and(j-p)<9.5:return
  b._last_s5m_book_scan_ts=j
  for _,a in list(b.s5m_candles.items()):
   m=a.end_ts-j
   if not(45.<=m<=165.)or j<a.start_ts+25.:continue
   f=await b.get_authoritative_open_strike(a)
   if f is None or f<=.0:continue
   v=read_shm_usd_anchor(a.asset,j,max_age_sec=3.)if not b.single_scan else{};i=b.usd_spot_hist.get(a.asset);c=v.get("usd_spot")
   if(not c or float(c)<=.0)and i and(j-float(i[-1][0]))<=5.:c=float(i[-1][1])
   if(not c or float(c)<=.0)and b.usd_direct_flags.get(a.asset,False):c=b.spots.get(a.asset,.0)
   if not c or float(c)<=.0:continue
   g=float(c);e=a.asset not in("BTC","ETH");h=abs(g-f)/f*1e2
   if h<(.14 if e else.085):continue
   d="UP"if g>f else"DOWN";o=b.get_return_bps(a.asset,15.)
   if(d=="UP"and o<-4.)or(d=="DOWN"and o>4.):continue
   n=evaluate_svi_digital_fair_value(a.asset,g,f,m,is_downward=False,dvol_annual_override=.42 if(b.single_scan and"fetch_json"in b.__dict__)else None,now_ts=j);l=float(n["p_yes"]if d=="UP"else n["p_no"]);r=abs(float(n.get("z_sigma")or.0))
   if r<(2.25 if e else 1.35)or l<(.935 if e else.905):continue
   u=a.up_token if d=="UP"else a.down_token;w=await b.fetch_json(f"{CLOB_URL}/book?token_id={u}",timeout=2.5)
   if not w:continue
   q=walk_l2_book_asks(w.get("asks")or[],BANKROLL_TICKETS["T1000"]["S5M_CHAINLINK_SNIPER"],fee_rate=a.fee_rate,min_l1_usd=18.)
   if not q.get("filled"):continue
   k=float(q["eff_px"]);s=l-k
   if.58<=k<=.86 and s>=.025:opps_out.append({"sleeve":"S5M_CHAINLINK_SNIPER","market":f"{a.asset} 5m {d} (TTE={m:.0f}s, dist={h:.3f}%, z={r:.2f})","ask_vwap":k,"p_model":round(l,4),"net_edge":round(s,4),"l1_usd":q["l1_usd"],"close_ts":a.end_ts})
   if.58<=k<=.86 and s>=(.055 if e else.045):await b.open_shadow_position(sleeve="S5M_CHAINLINK_SNIPER",dedupe_key=f"S5M_{a.asset}_{a.market_id}",asset_or_city=a.asset,title=f"{a.title} [5m Chainlink Sniper]",side_label=d,token_id=u,fee_rate=a.fee_rate,p_model=l,close_ts=a.end_ts,extra={"market_id":a.market_id,"condition_id":a.condition_id,"horizon":"5m","start_iso":a.start_iso,"end_iso":a.end_iso,"open_price":f,"dist_pct":round(h,4),"z_sigma":r},tp_target_px=.96,prefetched_book=w)
 async def discover_upcoming_15m_candles(d,now_ts):
  for k,j in list(d.preopen_15m_candles.items()):
   if j.start_ts<=now_ts+5.:d.preopen_15m_candles.pop(k,None)
  a=int(math.ceil(now_ts/9e2)*900);c=float(a)-now_ts
  if not(25.<=c<=250.):return
  g=datetime.fromtimestamp(now_ts,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
  for e in("BTC","ETH"):
   h=f"{e}_pre15m_{a}"
   if h in d.preopen_15m_candles:continue
   f=DOMINANCE_SERIES_SLUGS[e]["15m"];b=await d._fetch_series(f,5,3.5,g)
   if Z0(b,list):
    for l in b:
     i=parse_twap_candle_event(l,e,"15m")
     if i and abs(i.start_ts-a)<=2.:d.preopen_15m_candles[h]=i;break
 async def scan_and_manage_preopen_maker_straddles(c,opps_out,now_ts=None):
  if is_shadow_sleeve_quarantined("P1_PREOPEN_MAKER_STRADDLE"):
   if c.pending_preopen_straddles:c.pending_preopen_straddles.clear()
   return
  o=float(now_ts if now_ts is not None else time.time());v=int(math.ceil(o/9e2)*900);q=float(v)-o
  if 25.<=q<=250. and(o-c.last_preopen_discovery_ts)>=20.:c.last_preopen_discovery_ts=o;await c.discover_upcoming_15m_candles(o)
  J=float(Z1(c,"_last_p1_manage_ts",.0)or.0)
  if not c.single_scan and not c.pending_preopen_straddles and not(30.<=q<=245.):return
  if not c.single_scan and(o-J)<8.:return
  c._last_p1_manage_ts=o
  for h,H in list(c.pending_preopen_straddles.items()):
   b=H["spec"];n,m=await asyncio.gather(c.fetch_json(f"{CLOB_URL}/book?token_id={b.up_token}",timeout=2.5),c.fetch_json(f"{CLOB_URL}/book?token_id={b.down_token}",timeout=2.5));e=float(H["bid_px"]);s=o-float(H["posted_ts"])
   if n and s>=4.:
    x=n.get("asks")or[];C=min((float(a["price"])for a in x if float(a.get("size",0))>0),default=1.)
    if C<=e:H["up_filled"]=True
   if m and s>=4.:
    w=m.get("asks")or[];B=min((float(a["price"])for a in w if float(a.get("size",0))>0),default=1.)
    if B<=e:H["dn_filled"]=True
   if H["up_filled"]and H["dn_filled"]:
    c.pending_preopen_straddles.pop(h,None);d=round(2.*e,4);t={}
    for u,D in BANKROLL_TICKETS.items():R=max(5.,float(math.floor(D["P1_PREOPEN_MAKER_STRADDLE"]/max(.9,d))));O=round(R*d,2);t[u]={"filled":True,"vwap":d,"eff_px":d,"spent_usd":O,"fee_usd":.0,"shares":R,"l1_usd":1e2}
    G=f"P1_PREOPEN_MAKER_STRADDLE_{int(o)}_{b.market_id[-6:]}";Q=[{"token_id":b.up_token,"side":"UP","market_id":b.market_id,"label":"PRE_UP"},{"token_id":b.down_token,"side":"DOWN","market_id":b.market_id,"label":"PRE_DOWN"}];P={"position_id":G,"dedupe_key":h,"sleeve":"P1_PREOPEN_MAKER_STRADDLE","asset_or_city":b.asset,"title":f"{b.title} [Pre-Open Maker $0.48+$0.48]","side":"PRE_UP+PRE_DOWN","token_id":f"{b.up_token}|{b.down_token}","fee_rate":.0,"entry_ts":o,"entry_utc":datetime.now(timezone.utc).isoformat(),"close_ts":b.end_ts,"p_model_entry":1.,"entry_eff_px_t1000":d,"entry_vwap_t1000":d,"realized_edge_t1000":round(1.-d,4),"entry_best_bid":d,"last_bid":d,"maker_tp_px":None,"tier_fills":t,"extra":{"is_multi_leg_bundle":True,"guaranteed_payout":1.,"market_id":b.market_id,"legs":Q},"status":"OPEN"};c.open_positions[G]=P;c.entered_keys.add(h);c._append_ledger({"event":"SHADOW_ENTRY",**P});logger.info(f"[ENTRY:P1_PREOPEN_MAKER_STRADDLE] {P['title']} | BOTH LEGS FILLED @ ${d:.2f} -> $1.00 lock!");continue
   A=float(c.spots.get(b.asset)or H["posted_spot"]or.0);p=float(H["posted_spot"]or A or 1.);I=abs(A-p)/max(1e-9,p)*1e4
   if o>=(b.start_ts-10.)or I>18.:
    c.pending_preopen_straddles.pop(h,None);c.entered_keys.add(h)
    if not H["up_filled"]and not H["dn_filled"]:continue
    l=bool(H["up_filled"]);N=n if l else m;i,_=extract_best_bid((N or{}).get("bids")or[])
    if i<=.0:i=max(.01,e-.03)
    z=b.fee_rate*i*(1.-i);j=max(.0,i-z);k={};f={}
    for u,D in BANKROLL_TICKETS.items():K=max(5.,float(math.floor(D["P1_PREOPEN_MAKER_STRADDLE"]/max(.9,2.*e))));r=round(K*e,2);k[u]={"filled":True,"vwap":e,"eff_px":e,"spent_usd":r,"fee_usd":.0,"shares":K};f[u]=round(K*j-r,2)
    y={"position_id":f"P1_SCRATCH_{int(o)}_{b.market_id[-6:]}","dedupe_key":h,"sleeve":"P1_PREOPEN_MAKER_STRADDLE","asset_or_city":b.asset,"title":f"{b.title} [Pre-Open 1-Leg Scratch]","side":"PRE_UP_SCRATCH"if l else"PRE_DOWN_SCRATCH","token_id":b.up_token if l else b.down_token,"fee_rate":.0,"entry_ts":H["posted_ts"],"entry_utc":datetime.fromtimestamp(H["posted_ts"],tz=timezone.utc).isoformat(),"close_ts":b.end_ts,"closed_ts":o,"closed_utc":datetime.now(timezone.utc).isoformat(),"p_model_entry":.5,"entry_eff_px_t1000":e,"entry_vwap_t1000":e,"net_payout_per_share":round(j,4),"tier_fills":k,"tier_pnls_usd":f,"won":f.get("T1000",.0)>0,"status":"PREOPEN_ONE_LEG_SCRATCH"};c.closed_positions.append(y);c._append_ledger({"event":"SHADOW_CLOSE",**y});logger.info(f"[CLOSE:P1_PREOPEN_MAKER_STRADDLE] {y['title']} -> PREOPEN_ONE_LEG_SCRATCH | bid_exit=${i:.3f} net=${j:.4f} | PnL T1000=${f.get('T1000',.0):+.2f}")
  for _,b in list(c.preopen_15m_candles.items()):
   g=b.start_ts-o
   if not(40.<=g<=240.):continue
   h=f"P1_{b.asset}_{b.market_id}"
   if h in c.entered_keys or h in c.pending_preopen_straddles:continue
   if abs(c.get_return_bps(b.asset,15.))>8.:continue
   n,m=await asyncio.gather(c.fetch_json(f"{CLOB_URL}/book?token_id={b.up_token}",timeout=2.5),c.fetch_json(f"{CLOB_URL}/book?token_id={b.down_token}",timeout=2.5))
   if not n or not m:continue
   M,_=extract_best_bid(n.get("bids")or[]);L,_=extract_best_bid(m.get("bids")or[]);x=n.get("asks")or[];w=m.get("asks")or[];F=min((float(a["price"])for a in x if float(a.get("size",0))>0),default=1.);E=min((float(a["price"])for a in w if float(a.get("size",0))>0),default=1.)
   if F>=.49 and E>=.49 and.44<=M<=.51 and.44<=L<=.51:opps_out.append({"sleeve":"P1_PREOPEN_MAKER_STRADDLE","market":f"{b.asset} Pre-Open 15m Straddle (T-{g:.0f}s, asks={F:.2f}/{E:.2f})","ask_vwap":.96,"p_model":1.,"net_edge":.04,"l1_usd":1e2,"close_ts":b.end_ts});c.pending_preopen_straddles[h]={"spec":b,"bid_px":.48,"posted_ts":o,"posted_spot":float(c.spots.get(b.asset)or.0),"up_filled":False,"dn_filled":False};logger.info(f"[MAKER_POST:P1_PREOPEN_MAKER_STRADDLE] {b.title} | Resting $0.48 UP + $0.48 DOWN (T-{g:.0f}s)")
 async def resolve_via_gamma_market(g,pos):
  j=pos.get("extra")or{};f=str(j.get("market_id")or"");e=str(pos.get("token_id")or"");h=None
  if f:
   k=await g.fetch_json(f"{GAMMA_URL}/markets/{f}",timeout=4.)
   if Z0(k,dict):h=k
  if h is None and e:
   b=await g.fetch_json(f"{GAMMA_URL}/markets?clob_token_ids={e}",timeout=4.)
   if Z0(b,list)and b:h=b[0]
  if not Z0(h,dict)or not h.get("closed"):return None
  d=str(h.get("umaResolutionStatus")or"").strip().lower()
  if d and d!="resolved":return None
  c=h.get("clobTokenIds")
  if Z0(c,str):
   try:c=json.loads(c)
   except Z5:c=[]
  i=h.get("outcomePrices")
  if Z0(i,str):
   try:i=json.loads(i)
   except Z5:i=[]
  if not Z0(i,list)or len(i)<2:return None
  a=-1
  if Z0(c,list)and e in[str(t)for t in c]:a=[str(t)for t in c].index(e)
  else:a=0 if str(pos.get("side","YES")).upper()in("YES","UP")else 1
  if a<0 or a>=len(i):return None
  try:l=float(i[a])
  except Z5:return None
  if l>=.99:return 1.
  if l<=.01:return.0
  if d=="resolved"and.49<=l<=.51:return round(l,4)
  return None
 def _try_early_overround_bid_unwind(self,pos,legs_bids_spec,now):
  if(now-float(pos.get("entry_ts")or.0))<15.:return None
  b=pos.get("tier_fills")or{}
  if"T1000"not in b:return None
  g=float(b["T1000"].get("shares")or.0)
  if g<=.0:return None
  i=pos.get("extra")or{};f=float(i.get("guaranteed_payout")or pos.get("p_model_entry")or 1.);d=float(pos.get("entry_eff_px_t1000")or.99);h=float(pos["close_ts"])-now;e=pos.get("sleeve")in("C1_BINARY_COMPLETE_SET","NR0_ZERO_FEE_SLATE_ARB","N1_NEGRISK_CROSS_BOX","W3_WEATHER_SLATE_ARB","P1_PREOPEN_MAKER_STRADDLE")or float(i.get("max_payout")or 2.)<=1.001
  if e:a=max(d+.008,f+.004)
  elif h>3600.:a=max(d+.015,f+.005)
  else:a=max(d+.08,f+.08)
  j=walk_position_overround_bid_unwind(legs_bids_spec,g,min_net_proceeds_per_set=a)
  if not j.get("filled"):return None
  c={}
  for k,n in b.items():
   l=float(n.get("shares")or.0)
   if l<=.0:continue
   m=walk_position_overround_bid_unwind(legs_bids_spec,l,min_net_proceeds_per_set=a)
   if not m.get("filled"):return None
   c[k]=float(m["net_proceeds_per_set"])
  return float(j["net_proceeds_per_set"]),c
 async def manage_open_positions(n):
  m=time.time();ap=asyncio.get_running_loop();e=[];L={}
  for p,f in list(n.open_positions.items()):
   j=f["sleeve"];a7=f["token_id"]
   if j=="W3_WEATHER_SLATE_ARB":
    c=float(f["close_ts"]);ak=f.get("extra")or{};G=ak.get("legs")or[]
    if m<c+30.:
     N=None
     if(m-float(f.get("_last_book_poll_ts")or.0))>=30. and G:
      f["_last_book_poll_ts"]=m;N=await asyncio.gather(*[n.fetch_json(f"{CLOB_URL}/book?token_id={lg.get('token_id')or lg.get('yes_token','')}",timeout=2.5)for lg in G])
      if all(N):
       f["last_bid"]=round(sum(extract_best_bid((b or{}).get("bids")or[])[0]for b in N),4);aT=n._try_early_overround_bid_unwind(f,[{"bids":(b or{}).get("bids")or[],"fee_rate":.0,"fee_exponent":1.}for b in N],m)
       if aT is not None:e.append((p,"EARLY_OVERROUND_BID_UNWIND",aT[0],aT[1]));continue
     if(m-float(f.get("_last_gamma_chk_ts")or.0))<(30. if(N is not None and not all(N))else 120.):continue
     f["_last_gamma_chk_ts"]=m
    if G:
     Q=float(ak.get("guaranteed_payout")or 1.);l=await asyncio.gather(*[n.resolve_via_gamma_market({"token_id":lg.get("token_id")or lg.get("yes_token",""),"side":lg.get("side","YES"),"extra":{"market_id":lg["market_id"]}})for lg in G])
     if l and all(v is not None for v in l):h=round(sum(float(v)for v in l if v is not None),4);a6="SETTLED_WEATHER_SLATE_1X"if Q<=1.01 else"SETTLED_WEATHER_SLATE_NX";e.append((p,a6,max(Q,h),.0))
    continue
   H=f.get("extra")or{}
   if j in("D1_SAME_ORACLE_DOMINANCE_BOX","D1_4H_DOMINANCE_BOX","D1_QUIET_BOOK_BOX","D1_MAKER_ANCHOR_BOX","M3_LADDER_MONO_BOX","B3_BARRIER_MONO_BOX","C1_BINARY_COMPLETE_SET","CM_B3_PYTH_BARRIER_BOX","SP1_NBA_ZERO_FEE_BOX","ZERO_FEE_MAKER_ANCHOR_BOX","ZF_INTRADAY_MAKER_BOX","D2_12PM_BINANCE_BOX")or(H.get("leg_a")and H.get("leg_b")):
    i=f.get("extra")or{};s=i.get("leg_a")or{};t=i.get("leg_b")or{};c=float(f["close_ts"])
    if m<c+10.:
     an,ao=await asyncio.gather(n.fetch_json(f"{CLOB_URL}/book?token_id={s.get('token_id','')}",timeout=2.5),n.fetch_json(f"{CLOB_URL}/book?token_id={t.get('token_id','')}",timeout=2.5))
     if an and ao:
      aW,_=extract_best_bid(an.get("bids")or[]);aX,_=extract_best_bid(ao.get("bids")or[]);f["last_bid"]=round(aW+aX,4);aw=float(f.get("fee_rate")or.0);aR=n._try_early_overround_bid_unwind(f,[{"bids":an.get("bids")or[],"fee_rate":float(s.get("fee_rate",aw)),"fee_exponent":float(s.get("fee_exponent",1.))},{"bids":ao.get("bids")or[],"fee_rate":float(t.get("fee_rate",aw)),"fee_exponent":float(t.get("fee_exponent",1.))}],m)
      if aR is not None:e.append((p,"EARLY_OVERROUND_BID_UNWIND",aR[0],aR[1]));continue
     if(j=="C1_BINARY_COMPLETE_SET"and s.get("market_id")and s.get("market_id")==t.get("market_id")and(m-float(f.get("entry_ts")or.0))>=15.):e.append((p,"CTF_COMPLETE_SET_MERGED",1.,.0));continue
     if an and ao:continue
     if an or ao or(m-float(f.get("_last_gamma_chk_ts")or.0))<60.:continue
     f["_last_gamma_chk_ts"]=m
    aN,aO=await asyncio.gather(n.resolve_via_gamma_market({"token_id":s.get("token_id",""),"side":s.get("side","UP"),"extra":{"market_id":s.get("market_id","")}}),n.resolve_via_gamma_market({"token_id":t.get("token_id",""),"side":t.get("side","DOWN"),"extra":{"market_id":t.get("market_id","")}}))
    if aN is not None and aO is not None:h=round(float(aN)+float(aO),4);o="SETTLED_DOMINANCE_DOUBLE_2X"if h>=1.99 else"SETTLED_DOMINANCE_FLOOR_1X";e.append((p,o,h,.0));continue
    if j=="B3_BARRIER_MONO_BOX"and m>=c+9e2:
     aC=str(i.get("direction")or"UP").upper();ay=await ap.run_in_executor(None,fetch_binance_window_extremes_sync,f["asset_or_city"],float(f["entry_ts"]),c,"1m")
     if ay is not None:O,P,_=ay;az=float(s.get("strike")or.0);aA=float(t.get("strike")or.0);a8=(aC=="UP"and O>=az)or(aC=="DOWN"and P<=az);a9=(aC=="UP"and O>=aA)or(aC=="DOWN"and P<=aA);h=(1. if a8 else.0)+(.0 if a9 else 1.);e.append((p,"SETTLED_BARRIER_MONO_2X"if h>=1.99 else"SETTLED_BARRIER_MONO_1X",h,.0))
     continue
    if m>=c+360. and i.get("m15_start_iso"):
     aZ=14400. if str(s.get("horizon"))=="4h"else(9e2 if str(s.get("horizon"))=="15m"else 3e2);a_=14400. if str(t.get("horizon"))=="4h"else(9e2 if str(t.get("horizon"))=="15m"else 3e2);X=build_own_gamma_event_url(f["asset_or_city"],str(s.get("horizon")or"15m"),c-aZ);Y=build_own_gamma_event_url(f["asset_or_city"],str(t.get("horizon")or"5m"),c-a_);aG,aH=await asyncio.gather(n.fetch_json(X,timeout=4.),n.fetch_json(Y,timeout=4.));aM=parse_closed_gamma_event_settlement(aG,str(s.get("side")or"UP"),X);aP=parse_closed_gamma_event_settlement(aH,str(t.get("side")or"DOWN"),Y)
     if aM is not None and aP is not None:h=round(aM+aP,4);o=("SETTLED_ORACLE_DOUBLE_2X"if h>=1.99 else("SETTLED_ORACLE_FLOOR_1X"if h>=.99 else"SETTLED_ORACLE_LOSS_0X"));e.append((p,o,h,.0))
    continue
   if j=="DERIBIT_VERTICAL_SUPER_REP":
    i=f.get("extra")or{};c=float(f["close_ts"])
    if m<c:continue
    try:from src.polymarket_research.riskless_expansion_v6_engines import(resolve_deribit_vertical_super_rep_payout_async as z);av=await z(f,n,settlement_cache=L)
    except Z5:av=None
    if av is not None:a2,aY=av;i["verified_settlement"]=True;i["settlement_details"]=aY;e.append((p,"SETTLED_DERIBIT_VERIFIED_OUTCOME",float(a2),.0))
    continue
   if j in("N1_NEGRISK_CROSS_BOX","P1_PREOPEN_MAKER_STRADDLE","NR0_ZERO_FEE_SLATE_ARB")or bool(H.get("legs")):
    i=f.get("extra")or{};G=i.get("legs")or[];c=float(f["close_ts"])
    if i.get("v6_instant_realize"):
     if m>=c:e.append((p,"SETTLED_V6_INSTANT_LOCK",float(i.get("guaranteed_payout")or f.get("p_model_entry")or 1.),.0))
     continue
    Z=bool(G)and all(lg.get("token_id")and str(lg.get("venue","polymarket")).lower()=="polymarket"for lg in G)
    if not Z:
     if m>=c and i.get("guaranteed_payout"):e.append((p,"SETTLED_V6_GUARANTEED_FLOOR",float(i["guaranteed_payout"]),.0))
     continue
    if m<c+20.:
     M=None
     if(m-float(f.get("_last_book_poll_ts")or.0))>=30. and G:
      f["_last_book_poll_ts"]=m;M=await asyncio.gather(*[n.fetch_json(f"{CLOB_URL}/book?token_id={lg['token_id']}",timeout=2.5)for lg in G])
      if all(M):
       f["last_bid"]=round(sum(extract_best_bid((b or{}).get("bids")or[])[0]for b in M),4);aE=float(f.get("fee_rate")or.0);aS=n._try_early_overround_bid_unwind(f,[{"bids":(b or{}).get("bids")or[],"fee_rate":float(lg.get("fee_rate",aE)),"fee_exponent":float(lg.get("fee_exponent",1.))}for lg,b in zip(G,M)],m)
       if aS is not None:e.append((p,"EARLY_OVERROUND_BID_UNWIND",aS[0],aS[1]));continue
     if(m-float(f.get("_last_gamma_chk_ts")or.0))<(30. if(M is not None and not all(M))else 120.):continue
     f["_last_gamma_chk_ts"]=m
    l=await asyncio.gather(*[n.resolve_via_gamma_market({"token_id":lg["token_id"],"side":lg.get("side","YES"),"extra":{"market_id":lg.get("market_id","")}})for lg in G])
    if l and all(v is not None for v in l):h=round(sum(float(v)for v in l if v is not None)+float(i.get("guaranteed_coupon_per_share")or.0),4);e.append((p,"SETTLED_MULTI_LEG_ARB",h,.0))
    elif j=="P1_PREOPEN_MAKER_STRADDLE"and m>=c+9e2:e.append((p,"SETTLED_COMPLETE_SET_1X",1.,.0))
    elif i.get("v6_state_payoff_table")and i.get("guaranteed_payout")and m>=c+9e2:e.append((p,"SETTLED_V6_GUARANTEED_FLOOR",float(i["guaranteed_payout"]),.0))
    continue
   if j=="S2_EXACT_TWAP_LOCK":
    i=f.get("extra")or{};c=float(f["close_ts"])
    if m<c+12.:
     aJ=await n.fetch_json(f"{CLOB_URL}/book?token_id={a7}",timeout=2.5)
     if aJ:aU,_=extract_best_bid(aJ.get("bids")or[]);f["last_bid"]=aU
     continue
    y=await n.resolve_via_gamma_market(f)
    if y is not None:o="SETTLED_GAMMA_WIN"if y>=.99 else"SETTLED_GAMMA_LOSS";e.append((p,o,y,.0));continue
    if m>=c+120. and i.get("start_iso"):
     ab=build_own_gamma_event_url(f["asset_or_city"],str(i.get("horizon")or"15m"),i["start_iso"]);C=await n.fetch_json(ab,timeout=4.);A=parse_authoritative_close_price(C);F=float(i.get("open_price")or.0)
     if A is not None and F>.0:K=A>=F;ad=K if str(f.get("side")).upper()=="UP"else(not K);o="SETTLED_ORACLE_TWAP_WIN"if ad else"SETTLED_ORACLE_TWAP_LOSS";e.append((p,o,1. if ad else.0,.0))
    continue
   if j in("B1_CONVEX_TAIL_YES","B2_BARRIER_NO_LOCK"):
    I=f["asset_or_city"];k=float(f["extra"].get("strike")or.0);d=f["extra"].get("direction");ah=float(f.get("_last_wick_chk_ts")or.0)
    if k>0 and(m-ah)>=60.:
     f["_last_wick_chk_ts"]=m;U=float(f["extra"].get("start_ts")or f["entry_ts"]);a3=min(m,float(f["close_ts"]));ax=await ap.run_in_executor(None,fetch_binance_window_extremes_sync,I,U,a3,"1m")
     if ax is not None:
      O,P,_=ax;J=(d=="UP"and O>=k)or(d=="DOWN"and P<=k)
      if J:ac=1. if f["side"]=="YES"else.0;e.append((p,"BARRIER_1M_WICK_SETTLED",ac,.0));continue
   if(not n.single_scan and not is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK")and n.is_in_exact_twap_lock_window(m)and float(f["close_ts"])>m+120. and(m-float(f.get("_last_book_poll_ts")or.0))<20.):continue
   f["_last_book_poll_ts"]=m;bk=await n.fetch_json(f"{CLOB_URL}/book?token_id={a7}",timeout=3.)
   if bk:
    g,_=extract_best_bid(bk.get("bids")or[]);f["last_bid"]=g;au=f.get("maker_tp_px")
    if au and g>=float(au)and(m-f["entry_ts"])>=15.:e.append((p,"MAKER_TP_FILLED",float(au),.0));continue
    if j in("M1_SVI_MAKER_SCALP","M4_SHOCK_STRIKE_CATCHUP")and g>0 and(m-f["entry_ts"])>=30.:
     D=float(f["entry_vwap_t1000"]);aI=float(f["close_ts"])-m;aq=.085 if j=="M4_SHOCK_STRIKE_CATCHUP"else.075;W=9e2 if j=="M4_SHOCK_STRIKE_CATCHUP"else 3600.
     if g<=D-aq:q=CRYPTO_FEE_RATE*g*(1.-g);e.append((p,"HARD_STOP_SVI",max(.0,g-q),.0));continue
     if aI<=W:q=CRYPTO_FEE_RATE*g*(1.-g);e.append((p,"TIME_STOP",max(.0,g-q),.0));continue
    if j=="M2_STRIKE_CONVERGENCE"and g>0 and(m-f["entry_ts"])>=30.:
     D=float(f["entry_vwap_t1000"])
     if g<=max(.25,D-.22):q=CRYPTO_FEE_RATE*g*(1.-g);e.append((p,"SALVAGE_STOP",max(.0,g-q),.0));continue
   else:
    ag=float(f.get("_last_gamma_chk_ts")or.0)
    if(m-ag)>=60.:
     f["_last_gamma_chk_ts"]=m;y=await n.resolve_via_gamma_market(f)
     if y is not None:o="SETTLED_GAMMA_WIN"if y>=.99 else"SETTLED_GAMMA_LOSS";e.append((p,o,y,.0));continue
   if m>=float(f["close_ts"])+30.:
    y=await n.resolve_via_gamma_market(f)
    if y is not None:o="SETTLED_GAMMA_WIN"if y>=.99 else"SETTLED_GAMMA_LOSS";e.append((p,o,y,.0));continue
    if bk and j in("BOND1_UMA_RESOLUTION_CARRY","BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY")and m>=float(f["close_ts"])+9e2:
     u,aa=extract_best_bid(bk.get("bids")or[]);V=float(f.get("entry_eff_px_t1000")or f.get("entry_vwap_t1000")or.995);aK=float(f.get("fee_rate")or.0);a0=float((f.get("extra")or{}).get("fee_exponent")or 1.);R=u-(aK*((u*(1.-u))**a0)if aK>.0 else.0)
     if u>=.997 and aa>=25. and R>=V+.002:
      al=str((f.get("extra")or{}).get("market_id")or"");aL=await n.fetch_json(f"{GAMMA_URL}/markets/{al}",timeout=3.5)if al else None;aV=str((aL or{}).get("umaResolutionStatus")or"").strip().lower()if Z0(aL,dict)else""
      if aV=="disputed"or m>=float(f["close_ts"])+14400.:e.append((p,"UMA_DISPUTED_LOCK_PROFIT_RECYCLE",round(R,4),.0));continue
    if bk and j not in("BOND1_UMA_RESOLUTION_CARRY","SP2_NBA_ENDGAME_LOCK"):
     g,_=extract_best_bid(bk.get("bids")or[]);a5=bk.get("asks")or[];aD=min((float(a["price"])for a in a5 if float(a.get("size",0))>0),default=1.)
     if g>=.99:e.append((p,"SETTLED_WIN",1.,.0));continue
     if aD<=.01:e.append((p,"SETTLED_LOSS",.0,.0));continue
    if j in("S5M_CHAINLINK_SNIPER","S4H_CHAINLINK_CONVERGENCE")and m>=float(f["close_ts"])+120.:
     i=f.get("extra")or{}
     if i.get("start_iso"):
      ab=build_own_gamma_event_url(f["asset_or_city"],str(i.get("horizon")or"5m"),i["start_iso"]);C=await n.fetch_json(ab,timeout=4.);A=parse_authoritative_close_price(C);F=float(i.get("open_price")or.0)
      if A is not None and F>.0:K=A>=F;ad=K if str(f.get("side")).upper()=="UP"else(not K);o="SETTLED_ORACLE_TWAP_WIN"if ad else"SETTLED_ORACLE_TWAP_LOSS";e.append((p,o,1. if ad else.0,.0));continue
    if m>=float(f["close_ts"])+9e2:
     if j in("B1_CONVEX_TAIL_YES","B2_BARRIER_NO_LOCK"):
      I=f["asset_or_city"];k=float(f["extra"].get("strike")or.0);d=f["extra"].get("direction");U=float(f["extra"].get("start_ts")or f["entry_ts"]);aj=await ap.run_in_executor(None,fetch_binance_window_extremes_sync,I,U,float(f["close_ts"]),"1m")
      if aj is not None and k>0:O,P,_=aj;J=(d=="UP"and O>=k)or(d=="DOWN"and P<=k);ac=(1. if J else.0)if f["side"]=="YES"else(.0 if J else 1.);e.append((p,"SETTLED_VERIFIED_1M_ORACLE",ac,.0));continue
     elif j=="U1_DAILY_UPDOWN_LOCK":
      I=f["asset_or_city"];k=float(f["extra"]["strike"]);c=float(f["close_ts"]);E=await ap.run_in_executor(None,fetch_binance_window_extremes_sync,I,c-120.,c,"1m")
      if E is not None and k>0:x=E[2];ad=(x>=k)if str(f["side"]).upper()=="UP"else(x<k);e.append((p,"SETTLED_VERIFIED_1M_CLOSE",1. if ad else.0,.0));continue
     elif j in("M1_SVI_MAKER_SCALP","M2_STRIKE_CONVERGENCE","M4_SHOCK_STRIKE_CATCHUP"):
      I=f["asset_or_city"];k=float(f["extra"]["strike"]);a1=bool(f["extra"].get("is_downward"));c=float(f["close_ts"]);E=await ap.run_in_executor(None,fetch_binance_window_extremes_sync,I,c-120.,c,"1m")
      if E is not None and k>0:x=E[2];am=(x<k)if a1 else(x>k);ad=am if f["side"]=="YES"else(not am);e.append((p,"SETTLED_VERIFIED_1M_CLOSE",1. if ad else.0,.0));continue
  for p,aB,S,w in e:
   f=n.open_positions.pop(p,None)
   if not f:continue
   r={};B={};aF=(f.get("extra")or{}).get("legging_drag_usd_by_tier")or{};ar=w if Z0(w,dict)else{}
   for T,tf in f["tier_fills"].items():ae=float(tf["spent_usd"])+float(tf["fee_usd"]);af=float(ar.get(T,S));ai=float(tf["shares"])*af;aQ=round(ai-ae,2);r[T]=aQ;B[T]=round(aQ-float(aF.get(T,.0)or.0),2)
   at=r.get("T1000",.0)>0;f.update({"status":aB,"closed_ts":m,"closed_utc":datetime.now(timezone.utc).isoformat(),"net_payout_per_share":round(S,4),"tier_pnls_usd":r,"legging_adjusted_tier_pnls_usd":B,"won":at});n.closed_positions.append(f);n._append_ledger({"event":"SHADOW_CLOSE",**f});logger.info(f"[CLOSE:{f['sleeve']}] {f['title']} ({f['side']}) -> {aB} | PnL T100=${r.get('T100',0):+.2f} T1000=${r.get('T1000',0):+.2f} T5000=${r.get('T5000',0):+.2f}")
 def write_state_files(a,opps=None):
  from src.polymarket_research.riskless_protocol_v2_expansion import(bound_alpha124_closed_positions as j,build_alpha124_state_rollups as o);D=list(opps)if opps is not None else list(Z1(a,"top_opportunities",None)or[]);j(a,STRATEGY_EPOCH_MIN_TS,_is_pre_fix_uma_shock_or_expired_fill,max_keep=2500)
  if len(Z1(a,"authoritative_strike_cache",{}))>2000:
   for H in list(a.authoritative_strike_cache.keys())[:-1500]:a.authoritative_strike_cache.pop(H,None)
  b=list(a.open_positions.values());e=list(a.closed_positions)
  if len(a.entered_keys)>5000:B={str(p.get("dedupe_key")or"")for p in b};a.entered_keys=B|set(list(a.entered_keys)[-3000:])
  y=read_global_positions_shm();s=[p for I,J in(y.get("daemons")or{}).items()if I!="alpha124_shadow"and Z0(J,dict)for p in(J.get("positions")or[])];n=rank_opportunities_capital_auction(D,active_global_positions=b+s)[:25];a.top_opportunities=n;publish_global_positions_shm("alpha124_shadow",b);h,u,m=o(a,b,e,BANKROLL_TICKETS["T1000"].keys(),DOMINANCE_ASSETS,_filter_epoch_closed_positions,is_shadow_sleeve_quarantined);A=round(time.time(),3);f=a.__dict__.get("_dormant_ws_cache");C=len(f[2])if(Z0(f,tuple)and len(f)==3)else 0;v=sum(1 for I in list(a.uma_proposed_markets.values())if Z0(I,dict)and(.9<=float(I.get("bestBid")or.0)<=.9985 or.002<=float(I.get("bestAsk")or 1.)<=.1));c={"zerofee_binaries":len(Z1(a,"zerofee_general_binaries",None)or()),"uma_proposed":len(a.uma_proposed_markets),"uma_hot_bonds":v,"negrisk_convert_slates":len(Z1(a,"negrisk_convert_slates",None)or{}),"cal1_ladders":len(Z1(a,"cal1_ladders",None)or{}),"ws_subscribed_tokens":len(Z1(a,"_ws_subscribed_tokens",None)or()),"ws_shards_active":len(Z1(a,"_ws_shard_tokens",None)or{}),"dormant_ws_pinned_tokens":C,"maker_pending":(len(a.pending_maker_orders)+len(a.pending_maker_anchors)+len(a.pending_zero_fee_maker_anchors))}
  try:g=list(a.pending_maker_orders.copy().values())
  except RuntimeError:g=[]
  try:k=dict((Z1(a,"_live_bridge_emits_by_sleeve",None)or{}).copy())
  except RuntimeError:k={}
  try:l=dict(a.spots.copy())
  except RuntimeError:l={}
  d={"emitted_total":int(Z1(a,"_live_bridge_emits_total",0)or 0),"emitted_by_sleeve":k,"last_emit_ts":float(Z1(a,"_live_bridge_last_emit_ts",.0)or.0),"pending_maker_orders_count":len(g),"zero_fill_model_reasons":dict((Z1(a,"_zero_fill_model_reasons",None)or{}).copy())};t=a._resolve_gatling_starting_nav_usd();w={"updated_at_utc":datetime.now(timezone.utc).isoformat(),"updated_ts":A,"started_at":a.started_at,"cycle_count":a.cycle_count,"calibration":{"weather_sigma_c":a.weather_sigma_c,"barrier_wick_mult":a.barrier_wick_mult},"spots":l,"catalog_counts":c,"live_bridge_telemetry":d,"markets_monitored":{"weather_city_events":len(a.weather_events),"barrier_hit_rungs":len(a.barrier_rungs),"multistrike_ladders":len(a.strike_ladders),"negrisk_bracket_ladders":len(a.negrisk_ladders),"daily_updown_markets":len(a.daily_updown_markets),"pyth_daily_markets":len(a.pyth_daily_markets),"pyth_barrier_rungs":len(a.pyth_barrier_rungs),"pyth_close_ladders":len(a.pyth_close_ladders),"nba_zero_fee_games":len(a.nba_games),"live_nba_scoreboard_games":len(a.live_nba_board),"uma_proposed_markets":len(a.uma_proposed_markets),"negrisk_zero_fee_slates":len(a.negrisk_zero_slates),"negrisk_convert_slates":c["negrisk_convert_slates"],"zerofee_general_binaries":c["zerofee_binaries"],"cal1_ladders":c["cal1_ladders"],"ws_subscribed_tokens":c["ws_subscribed_tokens"],"counting_slates":len(a.counting_slates),"fomc_lp_markets":len(a.fomc_truth_legs)//2,"oil_senate_markets":len(a.oil_senate_truth_legs)//2,"hourly_12pm_pairs":len(a.hourly_12pm_markets),"same_oracle_dominance_pairs":len(a.dominance_pairs),"dominance_4h_pairs":len(a.dominance_4h_pairs),"exact_twap_lock_candles":len(a.twap_candles),"s5m_sniper_candles":len(a.s5m_candles),"s4h_candles":len(a.s4h_candles),"preopen_15m_candles":len(a.preopen_15m_candles)},"portfolio_realized_pnl_by_bankroll_usd":u,"gatling_projection":compute_gatling_trajectory_projection(starting_nav_usd=t),"by_sleeve":h,"per_strategy":h,"by_d1_asset":m,"open_positions_count":len(b),"pending_maker_orders_count":len(g),"pending_maker_anchors_count":len(a.pending_maker_anchors),"pending_zero_fee_maker_anchors_count":len(a.pending_zero_fee_maker_anchors),"pending_preopen_straddles_count":len(a.pending_preopen_straddles),"pending_maker_orders":[dict(x)for x in g if Z0(x,dict)],"open_positions":b,"recent_closed_positions":e[-30:],"v6_expansion":Z1(a,"_v6_expansion_stats",None)};G=STATE_FILE.with_suffix(".tmp");G.write_text(json.dumps(w,indent=2),encoding="utf-8");os.replace(G,STATE_FILE)
  if STATE_FILE==(DATA_DIR/"alpha124_shadow_state.json")or LIVE_ALPHA124_STATE_MIRROR_FILE!=(LIVE_POLYMARKET_DIR/"alpha124_shadow_state.json"):
   try:LIVE_ALPHA124_STATE_MIRROR_FILE.parent.mkdir(parents=True,exist_ok=True);E=LIVE_ALPHA124_STATE_MIRROR_FILE.with_suffix(".tmp");E.write_text(json.dumps({"updated_at_utc":w["updated_at_utc"],"updated_ts":A,"started_at":a.started_at,"cycle_count":a.cycle_count,"open_positions_count":len(b),"pending_maker_orders_count":len(a.pending_maker_orders),"catalog_counts":c,"live_bridge_telemetry":d,"markets_monitored":w["markets_monitored"],"by_sleeve":h,"per_strategy":h,"by_d1_asset":m},indent=2),encoding="utf-8");os.replace(E,LIVE_ALPHA124_STATE_MIRROR_FILE)
   except Z5:pass
  F=OPPS_FILE.with_suffix(".tmp");F.write_text(json.dumps({"updated_at_utc":w["updated_at_utc"],"top_opportunities":n},indent=2),encoding="utf-8");os.replace(F,OPPS_FILE);z=time.time();a.__dict__["_last_state_write_ts"]=z
  if(z-float(Z1(a,"_last_proj_write_ts",.0)))>=60.:
   a._last_proj_write_ts=z
   try:
    import importlib;import scripts.polymarket_daily_projections as _proj_mod;r=Z1(_proj_mod,"__file__",None)
    if r:
     i=Path(r).stat().st_mtime_ns;q=Z1(a,"_proj_mod_mtime_ns",None)
     if q is None:a._proj_mod_mtime_ns=i
     elif i!=q:_proj_mod=importlib.reload(_proj_mod);a._proj_mod_mtime_ns=i
    _proj_mod.write_live_projections_atomic(days=90)
   except Z5:pass
 def _get_state_io_executor(a):
  b=a.__dict__.get("_state_io_executor")
  if b is None:import concurrent.futures;b=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix="a124-state-io");a.__dict__["_state_io_executor"]=b
  return b
 async def write_state_files_async(b,opps):
  a=b.__dict__.get("_state_write_lock")
  if a is None:a=asyncio.Lock();b.__dict__["_state_write_lock"]=a
  async with a:c=asyncio.get_running_loop();await c.run_in_executor(b._get_state_io_executor(),b.write_state_files,list(opps))
 def _resolve_gatling_starting_nav_usd(d,default_nav_usd=49.12):
  a=Z1(d,"live_account_equity_usd",None)
  if a is not None:
   try:
    f=float(a)
    if f>.0:return f
   except Z5:pass
  try:
   c=LIVE_POLYMARKET_DIR/"live_harvester_state.json"
   if c.exists():
    e=json.loads(c.read_text(encoding="utf-8"));b=d._extract_reconciled_live_equity_usd(e)
    if b>.0:return b
  except Z5:pass
  return float(default_nav_usd)
 @staticmethod
 def _extract_reconciled_live_equity_usd(lh_d):
  if not Z0(lh_d,dict):return.0
  for c in("reconciled_nav_usd","locked_floor_equity","locked_box_payout_floor_equity_usd","live_bankroll","live_bankroll_usd","total_account_equity","total_account_equity_usd"):
   a=lh_d.get(c)
   if a is not None:
    try:
     b=float(a)
     if b>.0:return b
    except(Z7,Z6):continue
  return.0
 async def _run_bg_state_heartbeat(c):
  while not c.single_scan:
   await asyncio.sleep(30.);d=time.time();b=float(c.__dict__.get("_last_state_write_ts")or.0);a=float(c.__dict__.get("_last_main_loop_tick_mono")or.0)
   if((b<=.0 or(d-b)>=45.)and a>.0 and(time.monotonic()-a)<6e2):
    try:await c.write_state_files_async(list(Z1(c,"top_opportunities",None)or[]))
    except Z5:pass
 async def _run_bg_discovery(a):
  try:await a.discover_all_markets();a._evict_stale_caches()
  except Z5 as b:logger.warning(f"Background discovery notice: {b}")
 async def _run_bg_mid_crypto(b):
  try:a=[];await b.scan_multistrike_markets(a);await b.scan_daily_updown_locks(a);await b.scan_barrier_markets(a);b.cached_mid_opps=a
  except Z5 as c:logger.warning(f"Background mid-crypto scan notice: {c}")
 async def _run_bg_weather(b):
  try:a=[];await b.scan_weather_markets(a);b.cached_weather_opps=a
  except Z5 as c:logger.warning(f"Background weather scan notice: {c}")
 async def _get_pyth_intraday(f,asset,now_ts):
  g=PYTH_ASSET_CONFIG.get(asset.upper())
  if not g:return None
  b,_,_,_,c=g;e=f.pyth_intraday_cache.get(b);a=e[1]if(e is not None and(now_ts-e[0])<90.)else None
  if a is None:
   a=await asyncio.to_thread(fetch_yahoo_1m_intraday_sync,b,c)
   if a is not None:f.pyth_intraday_cache[b]=(now_ts,a)
  d=await asyncio.to_thread(fetch_pyth_intraday_or_spot_sync,asset,b,c,pyth_stream=Z1(f,"_pyth_hermes_stream",None),chainlink_stream=Z1(f,"_chainlink_ws",None),cached_yahoo=a,yahoo_ttl_sec=90.,use_pyth_hermes=not bool(Z1(f,"single_scan",False)),now_ts=now_ts);return d if d is not None else a
 async def scan_tradfi_and_sports_markets(a,opps_out):
  e=time.time()
  for b,d in(("tradfi_sports_nr",a._scan_tradfi_sports_nr_core),("phase2_macro_uma",a._scan_phase2_macro_counting_gas),("frontier_v2",a._scan_frontier_v2_sleeves),("frontier_v3",a._scan_frontier_v3_sleeves),("frontier_v4",a._scan_frontier_v4_sleeves)):
   try:await d(opps_out,e)
   except Z5 as c:logger.warning(f"[ALPHA-124] Sub-scanner {b} notice: {c}")
 def _resolve_lp1_game_start_ts(g,primary,raw_ev=None):
  def c(obj):
   if obj is None:return.0
   if Z0(obj,dict):
    for l in("start_ts","game_start_ts","kickoff_ts","tipoff_ts"):
     j=obj.get(l)
     if j is not None:
      try:h=float(j or.0)
      except(Z7,Z6):h=.0
      if h>.0:return h
    for l in("startTime","gameStartTime","startDate"):
     i=obj.get(l)
     if i:
      h=_parse_iso_ts(i)
      if h and float(h)>.0:return float(h)
    k=obj.get("markets")
    if Z0(k,(list,tuple)):
     for m in k:
      if Z0(m,dict):
       o=m.get("gameStartTime")or m.get("startTime")
       if o:
        h=_parse_iso_ts(o)
        if h and float(h)>.0:return float(h)
     if obj.get("endDate"):
      h=_parse_iso_ts(obj.get("endDate"))
      if h and float(h)>.0:return float(h)
    elif obj.get("endDate")and"end_ts"not in obj:
     h=_parse_iso_ts(obj.get("endDate"))
     if h and float(h)>.0:return float(h)
    return.0
   for n in("start_ts","game_start_ts","kickoff_ts","tipoff_ts"):
    j=Z1(obj,n,None)
    if j is not None:
     try:h=float(j or.0)
     except(Z7,Z6):h=.0
     if h>.0:return h
   return.0
  for b in(primary,raw_ev):
   a=c(b)
   if a>.0:return a
  e=""
  for b in(primary,raw_ev):
   if Z0(b,dict):e=str(b.get("event_id")or b.get("id")or"").strip()
   elif b is not None:e=str(Z1(b,"event_id","")or"").strip()
   if e:break
  if e:
   d=(Z1(g,"multisport_raw_events",None)or{}).get(e)
   if Z0(d,tuple)and len(d)>=2:
    a=c(d[1])
    if a>.0:return a
   elif Z0(d,dict):
    a=c(d)
    if a>.0:return a
   f=(Z1(g,"multi_sport_games",None)or{}).get(e);a=c(f)
   if a>.0:return a
  return.0
 async def _scan_tradfi_sports_nr_core(a,opps_out,now):
  ar=sorted({r.asset for r in a.pyth_barrier_rungs.values()if r.end_ts>now+120}|{rgs[0].asset for rgs in a.pyth_close_ladders.values()if rgs and rgs[0].end_ts>now+120});e={}
  for c4 in ar:
   fd=await a._get_pyth_intraday(c4,now)
   if fd:e[c4]=fd
  an=[]
  for r in a.pyth_barrier_rungs.values():
   if r.end_ts<=now+120 or r.asset not in e:continue
   br=float(e[r.asset]["spot"])
   if br>0 and abs(math.log(r.strike/br))<=.25:an.append(r)
  L=[]
  for rgs in a.pyth_close_ladders.values():
   for rc in rgs:
    if rc.end_ts<=now+120 or rc.asset not in e:continue
    br=float(e[rc.asset]["spot"])
    if br>0 and abs(math.log(rc.strike/br))<=.14:L.append(rc)
  bj=([r.yes_token for r in an]+[r.no_token for r in an]+[rc.yes_token for rc in L]+[rc.no_token for rc in L]);ao=await a.fetch_books_batch(bj,timeout=3.5)if bj else{};B=[];G=collections.defaultdict(list)
  for r in an:
   ac,I=ao.get(r.yes_token),ao.get(r.no_token)
   if not ac or not I:continue
   dh=PYTH_ASSET_CONFIG[r.asset];_,o,T,z,_=dh;fd=e[r.asset];cs=float(fd["spot"]);i=now>=r.start_ts;bq=window_extremes_from_bars(fd["bars"],r.start_ts,now)if i else None
   if not Z1(a,"riskless_bridge_only",False)and i and now>=r.start_ts+3e2 and T and o in("EQUITY_RTH","CME_23H")and bq is not None and f"B4_PYTH_{r.market_id}"not in a.entered_keys:
    dm,dn=bq;co=.0015 if o=="EQUITY_RTH"else max(.008,2.5*z);bP=.78 if o=="EQUITY_RTH"else.88
    if(r.direction=="UP"and dm>=r.strike*(1.+co))or(r.direction=="DOWN"and dn<=r.strike*(1.-co)):
     cF,_=extract_best_bid(ac.get("bids")or[]);bs=walk_l2_book_asks(ac.get("asks")or[],1e2,fee_rate=r.fee_rate,min_l1_usd=15.,max_ask_px=.99,fee_exponent=r.fee_exponent)
     if bs.get("filled")and cF>=bP and.85<=float(bs["eff_px"])<=.986:opps_out.append({"sleeve":"B4_TOUCHED_BARRIER_WICK_LOCK","market":f"{r.asset} Pyth Breached Wick Lock: {r.question}","ask_vwap":bs["eff_px"],"p_model":1.,"net_edge":round(1.-float(bs["eff_px"]),4),"l1_usd":bs["l1_usd"]});await a.open_shadow_position(sleeve="B4_TOUCHED_BARRIER_WICK_LOCK",dedupe_key=f"B4_PYTH_{r.market_id}",asset_or_city=r.asset,title=r.question,side_label="YES",token_id=r.yes_token,fee_rate=r.fee_rate,p_model=1.,close_ts=r.end_ts,extra={"market_id":r.market_id,"condition_id":r.condition_id,"strike":r.strike,"direction":r.direction,"session_class":o,"fee_exponent":r.fee_exponent},prefetched_book=ac);continue
   bZ=walk_l2_book_asks(ac.get("asks")or[],35.,fee_rate=r.fee_rate,min_l1_usd=8.,fee_exponent=r.fee_exponent);bY=walk_l2_book_asks(I.get("asks")or[],35.,fee_rate=r.fee_rate,min_l1_usd=8.,fee_exponent=r.fee_exponent);cP={"asset":r.asset,"event_id":r.event_id,"series_slug":str(Z1(r,"series_slug","")or""),"question":str(Z1(r,"question","")or""),"description":str(Z1(r,"description","")or""),"event_title":str(Z1(r,"event_title","")or""),"strike":r.strike,"direction":r.direction,"market_id":r.market_id,"condition_id":r.condition_id,"yes_token":r.yes_token,"no_token":r.no_token,"fee_rate":r.fee_rate,"fee_exponent":r.fee_exponent,"neg_risk":bool(Z1(r,"neg_risk",False)),"neg_risk_market_id":str(Z1(r,"neg_risk_market_id","")or""),"uma_resolution_status":str(Z1(r,"uma_resolution_status","")or""),"neg_risk_augmented":bool(Z1(r,"neg_risk_augmented",False)),"is_other_outcome":bool(Z1(r,"is_other_outcome",False)),"is_placeholder_outcome":bool(Z1(r,"is_placeholder_outcome",False)),"cancel_rule_tag":str(Z1(r,"cancel_rule_tag","")or""),"tz_tag":str(Z1(r,"tz_tag","")or""),"oracle_feed":str(Z1(r,"oracle_feed","")or""),"desc_rule_sig":str(Z1(r,"desc_rule_sig","")or""),"ask_yes":bZ.get("vwap")if bZ.get("filled")else None,"ask_no":bY.get("vwap")if bY.get("filled")else None,"bk_yes":ac,"bk_no":I,"start_ts":r.start_ts,"end_ts":r.end_ts};B.append(cP);G[r.event_id].append(cP)
   if Z1(a,"riskless_bridge_only",False)and not a.single_scan:continue
   ai=compute_effective_trading_hours(now,r.end_ts,o);bk=is_same_continuous_session(now,r.end_ts,o);aE=bq is not None and((r.direction=="UP"and bq[0]>=r.strike*(1.-z))or(r.direction=="DOWN"and bq[1]<=r.strike*(1.+z)))
   if i and T and bk and not aE and.25<=ai<=3.5:
    df=evaluate_pyth_session_barrier_no_lock(cs,r.strike,r.direction,ai,float(fd["sigma_session"]),z);aO=float(df["p_no"])
    if aO>=.94:
     cq,_=extract_best_bid(I.get("bids")or[]);bu=walk_l2_book_asks(I.get("asks")or[],1e2,fee_rate=r.fee_rate,min_l1_usd=15.,fee_exponent=r.fee_exponent)
     if bu.get("filled")and.78<=float(bu["eff_px"])<=.955 and cq>0 and(float(bu["vwap"])-cq)<=.04:
      bo=aO-float(bu["eff_px"]);dk=evaluate_barrier_no_net_ev(1.-aO,float(bu["vwap"]),fee_rate=r.fee_rate)
      if bo>=.025:opps_out.append({"sleeve":"CM_B2_PYTH_SESSION_NO_LOCK","market":f"{r.asset} Pyth NO ({ai:.1f}h sess): {r.question}","ask_vwap":bu["eff_px"],"p_model":aO,"net_edge":round(bo,4),"l1_usd":bu["l1_usd"]})
      if bo>=.035 and dk["eligible"]:await a.open_shadow_position(sleeve="CM_B2_PYTH_SESSION_NO_LOCK",dedupe_key=f"CMB2_{r.market_id}",asset_or_city=r.asset,title=r.question,side_label="NO",token_id=r.no_token,fee_rate=r.fee_rate,p_model=aO,close_ts=r.end_ts,extra={"market_id":r.market_id,"condition_id":r.condition_id,"strike":r.strike,"direction":r.direction,"eff_session_hours":round(ai,2),"fee_exponent":r.fee_exponent},prefetched_book=I)
   bT=a.prev_pyth_spots.get(r.asset,.0)
   if i and not a.single_scan and is_in_scheduled_macro_catalyst_window(now)[0]and(now-float(Z1(a,"_last_macro_rss_ts",.0)))>=2.:a._last_macro_rss_ts=now;await asyncio.to_thread(poll_macro_catalyst_feeds_sync,now)
   if i and T and bk and not aE and bT>.0:
    Q=evaluate_pyth_catalyst_shock(r.asset,bT,cs,r.strike,r.direction,ai,float(fd["sigma_session"]),now)
    if Q.get("eligible"):
     al=str(Q["side"]);c3=r.yes_token if al=="YES"else r.no_token;cR=ac if al=="YES"else I;bF=walk_l2_book_asks(cR.get("asks")or[],BANKROLL_TICKETS["T1000"]["CM_SHOCK_PYTH_CATALYST"],fee_rate=r.fee_rate,min_l1_usd=15.,fee_exponent=r.fee_exponent)
     if bF.get("filled")and.18<=float(bF["eff_px"])<=.88:
      bU=float(Q["p_fair"])-float(bF["eff_px"])
      if bU>=.045:opps_out.append({"sleeve":"CM_SHOCK_PYTH_CATALYST","market":f"{r.asset} [{Q['catalyst']}] {al}: {r.question}","ask_vwap":bF["eff_px"],"p_model":Q["p_fair"],"net_edge":round(bU,4),"l1_usd":bF["l1_usd"],"close_ts":r.end_ts});await a.open_shadow_position(sleeve="CM_SHOCK_PYTH_CATALYST",dedupe_key=f"CMSHK_{r.market_id}_{al}_{int(now//900)}",asset_or_city=r.asset,title=f"{r.question} [{Q['catalyst']}]",side_label=al,token_id=c3,fee_rate=r.fee_rate,p_model=float(Q["p_fair"]),close_ts=r.end_ts,extra={"market_id":r.market_id,"condition_id":r.condition_id,"catalyst":Q["catalyst"],"delta_p":Q["delta_p"],"ret_pct":Q["ret_pct"],"fee_exponent":r.fee_exponent},tp_target_px=min(.95,round(float(bF["eff_px"])+.06,3)),prefetched_book=cR)
  for c4,dl in e.items():a.prev_pyth_spots[c4]=float(dl["spot"])
  ab=[]
  for rc in L:
   ac,I=ao.get(rc.yes_token),ao.get(rc.no_token)
   if not ac or not I:continue
   bZ=walk_l2_book_asks(ac.get("asks")or[],35.,fee_rate=rc.fee_rate,min_l1_usd=8.,fee_exponent=rc.fee_exponent);bY=walk_l2_book_asks(I.get("asks")or[],35.,fee_rate=rc.fee_rate,min_l1_usd=8.,fee_exponent=rc.fee_exponent);ab.append({"asset":rc.asset,"strike":rc.strike,"is_downward":rc.is_downward,"market_id":rc.market_id,"condition_id":rc.condition_id,"yes_token":rc.yes_token,"no_token":rc.no_token,"fee_rate":rc.fee_rate,"fee_exponent":rc.fee_exponent,"ask_yes":bZ.get("vwap")if bZ.get("filled")else None,"ask_no":bY.get("vwap")if bY.get("filled")else None,"bk_yes":ac,"bk_no":I,"end_ts":rc.end_ts,**{k:Z1(rc,k,"")for k in("event_id","series_slug","question","description","event_title","neg_risk","neg_risk_market_id","uma_resolution_status","neg_risk_augmented","is_other_outcome","is_placeholder_outcome","cancel_rule_tag","tz_tag","oracle_feed","desc_rule_sig")}});dh=PYTH_ASSET_CONFIG[rc.asset];_,o,T,z,_=dh;fd=e[rc.asset];bh=compute_effective_trading_hours(now,rc.end_ts,o)
   if T and is_same_continuous_session(now,rc.end_ts,o)and.08<=bh<=.75:
    aA=evaluate_pyth_session_close_lock(float(fd["spot"]),rc.strike,rc.is_downward,bh,float(fd["sigma_session"]),z)
    if aA["eligible"]:
     aP=str(aA["side"]);dg=rc.yes_token if aP=="YES"else rc.no_token;cT=ac if aP=="YES"else I;cp,_=extract_best_bid(cT.get("bids")or[]);bE=walk_l2_book_asks(cT.get("asks")or[],1e2,fee_rate=rc.fee_rate,min_l1_usd=15.,fee_exponent=rc.fee_exponent)
     if bE.get("filled")and.78<=float(bE["eff_px"])<=.955 and cp>0 and(float(bE["vwap"])-cp)<=.04:
      bn=float(aA["p_lock"])-float(bE["eff_px"])
      if bn>=.02:opps_out.append({"sleeve":"CM_U1_PYTH_CLOSE_LOCK","market":f"{rc.asset} Close Lock ({aP}, z={aA['z_session']:.2f}): {rc.question}","ask_vwap":bE["eff_px"],"p_model":aA["p_lock"],"net_edge":round(bn,4),"l1_usd":bE["l1_usd"]})
      if bn>=.03:await a.open_shadow_position(sleeve="CM_U1_PYTH_CLOSE_LOCK",dedupe_key=f"CMU1_{rc.market_id}_{aP}",asset_or_city=rc.asset,title=rc.question,side_label=aP,token_id=dg,fee_rate=rc.fee_rate,p_model=float(aA["p_lock"]),close_ts=rc.end_ts,extra={"market_id":rc.market_id,"condition_id":rc.condition_id,"strike":rc.strike,"z_session":aA["z_session"],"fee_exponent":rc.fee_exponent},prefetched_book=cT)
  for bc,aG in e.items():
   cO=PYTH_ASSET_CONFIG.get(bc)
   if not cO:continue
   _,bJ,cH,_,_=cO;aZ=[rh for rh in B if rh["asset"]==bc and rh.get("ask_no")is not None]
   if not aZ:continue
   A=min(aZ,key=lambda x:(float(x["end_ts"]),abs(math.log(float(x["strike"])/max(1e-6,float(aG["spot"]))))));cG=compute_effective_trading_hours(now,float(A["end_ts"]),bJ);c2=is_same_continuous_session(now,float(A["end_ts"]),bJ);aR,dj=extract_best_bid(A["bk_no"].get("bids")or[]);S,cx=a._best_ask_sz(A["bk_no"]);a._record_market_telemetry(key=f"PYTH_SNAP_{bc}",min_interval_sec=120.,now_ts=now,sig=(round(float(aG["spot"]),3),round(S,3),round(aR,3)),payload={"type":"PYTH_ASSET_SESSION_SNAP","asset":bc,"session_class":bJ,"exact_directional_ok":cH,"spot":round(float(aG["spot"]),4),"sigma_session":aG["sigma_session"],"eff_session_hours":round(cG,2),"same_session":c2,"near_strike":A["strike"],"near_dir":A["direction"],"near_ask_no":round(S,4)if S<1. else None,"near_bid_no":round(aR,4)if aR>0 else None,"near_ask_l1_usd":round(S*cx,2)if S<1. else.0})
  m=[]
  for bR,aj in G.items():
   if len(aj)<2:continue
   bI=detect_barrier_monotonicity_boxes(aj,fee_rate=.0,max_box_cost_net=1.15,require_identity=True)
   if bI:cD=bI[0];a._record_market_telemetry(key=f"CMB3_DIAG_{bR}",min_interval_sec=90.,now_ts=now,sig=(cD["direction"],cD["low_strike"],cD["high_strike"],cD["box_cost_net"]),payload={"type":"PYTH_BARRIER_MONO_BEST","asset":aj[0]["asset"],"event_id":bR,"net_box_l1":cD["box_cost_net"],"label":cD["label"]})
   de={str(q["yes_token"]):q for q in aj};dd={str(q["no_token"]):q for q in aj}
   for ba in bI:
    if float(ba["box_cost_net"])>1.035:continue
    qy,qn=de.get(ba["yes_token"]),dd.get(ba["no_token"])
    if qy and qn:la={"token_id":ba["yes_token"],"opp_token_id":ba["yes_opp_token"],"condition_id":ba["leg_yes_condition_id"],"side":"YES","label":f"YES_{ba['direction']}","market_id":ba["leg_yes_market_id"],"fee_rate":float(qy.get("fee_rate",.0)),"fee_exponent":float(qy.get("fee_exponent",1.)),"strike":float(qy["strike"])};lb={"token_id":ba["no_token"],"opp_token_id":ba["no_opp_token"],"condition_id":ba["leg_no_condition_id"],"side":"NO","label":f"NO_{ba['direction']}","market_id":ba["leg_no_market_id"],"fee_rate":float(qn.get("fee_rate",.0)),"fee_exponent":float(qn.get("fee_exponent",1.)),"strike":float(qn["strike"])};m.append((qy["asset"],f"CMB3_MONO_{ba['leg_yes_market_id']}_{ba['leg_no_market_id']}",la,lb,qy["bk_yes"],qn["bk_no"],float(qy["end_ts"]),f"{qy['asset']} Pyth Box {ba['label']}"))
  aS=detect_pyth_calendar_inclusion_boxes(B,max_box_cost_net=1.15,require_identity=True)
  if aS:ch=aS[0];a._record_market_telemetry(key=f"CMB3_CAL_BEST_{ch['asset']}",min_interval_sec=90.,now_ts=now,sig=(ch["direction"],ch["strike"],ch["box_cost_net"]),payload={"type":"PYTH_CALENDAR_BEST","asset":ch["asset"],"net_box_l1":ch["box_cost_net"],"label":ch["label"]})
  for cg in aS:
   if float(cg["box_cost_net"])>1.035:continue
   qy,qn=cg["yes_row"],cg["no_row"];la={"token_id":qy["yes_token"],"opp_token_id":qy["no_token"],"condition_id":qy["condition_id"],"side":"YES","label":"YES_LONG","market_id":qy["market_id"],"fee_rate":float(qy.get("fee_rate",.0)),"fee_exponent":float(qy.get("fee_exponent",1.)),"strike":float(qy["strike"])};lb={"token_id":qn["no_token"],"opp_token_id":qn["yes_token"],"condition_id":qn["condition_id"],"side":"NO","label":"NO_SHORT","market_id":qn["market_id"],"fee_rate":float(qn.get("fee_rate",.0)),"fee_exponent":float(qn.get("fee_exponent",1.)),"strike":float(qn["strike"])};m.append((cg["asset"],f"CMB3_CAL_{qy['market_id']}_{qn['market_id']}",la,lb,qy["bk_yes"],qn["bk_no"],float(cg["close_ts"]),f"{cg['asset']} Calendar Box {cg['label']}"))
  aT=detect_pyth_close_vs_hit_boxes(ab,B,now_ts=now,max_box_cost_net=1.15,require_identity=True)
  if aT:ck=aT[0];a._record_market_telemetry(key=f"CMB3_CVH_BEST_{ck['asset']}",min_interval_sec=90.,now_ts=now,sig=(ck["strike_hit"],ck["strike_close"],ck["box_cost_net"]),payload={"type":"PYTH_CLOSE_VS_HIT_BEST","asset":ck["asset"],"net_box_l1":ck["box_cost_net"],"label":ck["label"]})
  for ci in aT:
   if float(ci["box_cost_net"])>1.035:continue
   qy,qn=ci["yes_row"],ci["no_row"];la={"token_id":qy["yes_token"],"opp_token_id":qy["no_token"],"condition_id":qy["condition_id"],"side":"YES","label":"YES_HIT","market_id":qy["market_id"],"fee_rate":float(qy.get("fee_rate",.0)),"fee_exponent":float(qy.get("fee_exponent",1.)),"strike":float(qy["strike"])};lb={"token_id":qn["no_token"],"opp_token_id":qn["yes_token"],"condition_id":qn["condition_id"],"side":"NO","label":"NO_CLOSE","market_id":qn["market_id"],"fee_rate":float(qn.get("fee_rate",.0)),"fee_exponent":float(qn.get("fee_exponent",1.)),"strike":float(qn["strike"])};m.append((ci["asset"],f"CMB3_CVH_{qy['market_id']}_{qn['market_id']}",la,lb,qy["bk_yes"],qn["bk_no"],float(ci["close_ts"]),f"{ci['asset']} Close-vs-Hit Box {ci['label']}"))
  m.sort(key=lambda x:((float(x[6])-now)>64800.,float(x[6])))
  for aI,be,la,lb,N,O,a7,aJ in m:
   bX=walk_equal_shares_dominance_box(N.get("asks")or[],O.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["CM_B3_PYTH_BARRIER_BOX"],fee_rate_a=float(la["fee_rate"]),fee_rate_b=float(lb["fee_rate"]),fee_exponent_a=float(la.get("fee_exponent",1.)),fee_exponent_b=float(lb.get("fee_exponent",1.)),max_box_cost_net=.994,min_shares=6,min_box_notional_usd=5.5)
   if bX.get("filled"):
    opps_out.append({"sleeve":"CM_B3_PYTH_BARRIER_BOX","market":aJ,"ask_vwap":round(float(bX["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(bX["box_cost_net"]),4),"l1_usd":bX["l1_usd"],"close_ts":a7});R=False
    if float(bX["box_cost_net"])<=.993 and(a7-now)<=172800.:R=a.emit_live_two_leg_box_candidate(sleeve_source="CM_B3_PYTH_BARRIER_BOX",box_type="BARRIER_MONO",asset=aI,dedupe_key=be,leg_a=la,leg_b=lb,bk_a=N,bk_b=O,close_ts=a7,now_ts=now,k_low=min(float(la.get("strike")or 1e2),float(lb.get("strike")or 1e2)),k_high=max(float(la.get("strike")or 1e2),float(lb.get("strike")or 1e2)))
    if(a7-now)<=172800.:await a.open_shadow_two_leg_box(sleeve="CM_B3_PYTH_BARRIER_BOX",dedupe_key=be,asset=aI,title=aJ,leg_a=la,leg_b=lb,bk_a=N,bk_b=O,close_ts=a7,max_box_cost_net=.994,extra={"is_pyth_zero_fee_box":True})
    if not R:a.post_zero_fee_maker_anchor_box("CM_B3",aI,f"ZFA_{be}",la,lb,N,O,a7,aJ,now,live_emit_only=bool((a7-now)<=172800.))
   else:a.post_zero_fee_maker_anchor_box("CM_B3",aI,f"ZFA_{be}",la,lb,N,O,a7,aJ,now)
  for f in list(a.nba_games.values()):
   if now>f.tipoff_ts+6.*3600.:a.nba_games.pop(f.event_id,None);continue
   cy=f.margin_legs+f.total_legs;by=sorted({lg.token_id for lg in cy})
   if len(by)<4:continue
   D=await a.fetch_books_batch(by,timeout=3.5);ah={}
   for du,I in D.items():
    da,_=a._best_ask_sz(I);cn=I.get("asks")or[];cC=sum(float(lv.get("size",.0)or.0)for lv in cn[:4]);b6=sum(float(lv.get("price",.0)or.0)*float(lv.get("size",.0)or.0)for lv in cn[:4])
    if.0<da<1. and cC>=5. and b6>=1.:ah[du]=da
   aU=detect_nba_dominance_boxes(f,ah,max_box_cost_net=1.12)
   if aU:
    b0=aU[0];do,dp=b0["leg_a"],b0["leg_b"];c7=D.get(do.token_id)or{};c8=D.get(dp.token_id)or{};cU,dr=a._best_ask_sz(c7);cV,ds=a._best_ask_sz(c8);cW,_=extract_best_bid(c7.get("bids")or[]);cX,_=extract_best_bid(c8.get("bids")or[]);aa=[]
    if cW>0 and(cU-cW)>=.02:aa.append(round(min(cW+.01,cU-.01)+cV,4))
    if cX>0 and(cV-cX)>=.02:aa.append(round(cU+min(cX+.01,cV-.01),4))
    bi=min(aa)if aa else None;a._record_market_telemetry(key=f"NBA_BOX_{f.event_id}",min_interval_sec=45.,now_ts=now,sig=(b0["label"],b0["box_cost_net"],bi),payload={"type":"NBA_ZERO_FEE_BOX_BEST","event_id":f.event_id,"game":f.title,"box_kind":b0["box_kind"],"in_play":bool(now>=f.tipoff_ts),"sec_from_tipoff":round(now-f.tipoff_ts,0),"best_label":b0["label"],"leg_a_ask":round(cU,4),"leg_a_bid":round(cW,4)if cW>0 else None,"leg_b_ask":round(cV,4),"leg_b_bid":round(cX,4)if cX>0 else None,"net_box_l1":b0["box_cost_net"],"maker_anchor_box_l1":bi,"l1_min_usd":round(min(cU*dr,cV*ds),2),"middle_pts":b0["middle_width_pts"]})
   for nb in aU:
    if float(nb["box_cost_net"])>1.06:continue
    ae,af=nb["leg_a"],nb["leg_b"];N,O=D.get(ae.token_id),D.get(af.token_id)
    if not N or not O:continue
    bC={"token_id":ae.token_id,"opp_token_id":ae.opp_token_id,"condition_id":ae.condition_id,"side":ae.side_label,"label":ae.display_label,"market_id":ae.market_id,"fee_rate":ae.fee_rate,"fee_exponent":ae.fee_exponent,"strike":float(ae.threshold)};bD={"token_id":af.token_id,"opp_token_id":af.opp_token_id,"condition_id":af.condition_id,"side":af.side_label,"label":af.display_label,"market_id":af.market_id,"fee_rate":af.fee_rate,"fee_exponent":af.fee_exponent,"strike":float(af.threshold)}
    if float(nb["box_cost_net"])>.994:a.post_zero_fee_maker_anchor_box("SP1_NBA","NBA",f"ZFA_SP1_{f.event_id}_{ae.token_id[-8:]}_{af.token_id[-8:]}",bC,bD,N,O,float(nb["close_ts"]),f"{f.title} [{nb['label']}]",now,prefetched_books=D);continue
    aB=walk_equal_shares_dominance_box(N.get("asks")or[],O.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["SP1_NBA_ZERO_FEE_BOX"],fee_rate_a=ae.fee_rate,fee_rate_b=af.fee_rate,fee_exponent_a=ae.fee_exponent,fee_exponent_b=af.fee_exponent,max_box_cost_net=.994,min_shares=8,min_box_notional_usd=7.);a1=aB if(aB.get("filled")and float(aB["box_cost_net"])<=.992)else a._walk_2l_live_clip(N,O,bC,bD,.992);aw=(172800. if(a.is_sleeve_grad8_ready("SP1_NBA_ZERO_FEE_BOX")or a._can_emit_zero_loss_math_live("SP1_NBA_ZERO_FEE_BOX",float(nb["close_ts"]),now))else 86400.);E=float(Z1(f,"tipoff_ts",.0)or.0);P=bool(E>.0 and now>=(E-60.));K=False
    if(not P and a1.get("filled")and float(a1["box_cost_net"])<=.992 and.0<(float(nb["close_ts"])-now)<=aw):aK=float(Z1(ae,"threshold",.0)or.0);aL=float(Z1(af,"threshold",.0)or.0);cA=min(aK,aL)if(aK>.0 and aL>.0)else.0;cz=max(aK,aL)if(aK>.0 and aL>.0)else.0;K=a.emit_live_two_leg_box_candidate(sleeve_source="SP1_NBA_ZERO_FEE_BOX",box_type="NBA_DOMINANCE",asset="NBA",dedupe_key=f"SP1_{f.event_id}_{ae.token_id[-8:]}_{af.token_id[-8:]}",leg_a=bC,leg_b=bD,bk_a=N,bk_b=O,close_ts=float(nb["close_ts"]),now_ts=now,k_low=cA,k_high=cz,max_box_cost_override=.992,extra_fields={"middle_width_pts":float(nb.get("middle_width_pts",.0)or.0),"game_start_ts":E,"in_play_sports":P})
    if aB.get("filled"):
     opps_out.append({"sleeve":"SP1_NBA_ZERO_FEE_BOX","market":f"NBA {f.title}: {nb['label']} (mid={nb['middle_width_pts']}pt)","ask_vwap":round(float(aB["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(aB["box_cost_net"]),4),"l1_usd":aB["l1_usd"],"close_ts":nb["close_ts"]});await a.open_shadow_two_leg_box(sleeve="SP1_NBA_ZERO_FEE_BOX",dedupe_key=f"SP1_{f.event_id}_{ae.token_id[-8:]}_{af.token_id[-8:]}",asset="NBA",title=f"{f.title} [{nb['label']}]",leg_a=bC,leg_b=bD,bk_a=N,bk_b=O,close_ts=float(nb["close_ts"]),max_box_cost_net=.994,extra={"is_nba_zero_fee_box":True,"box_kind":nb["box_kind"],"middle_width_pts":nb["middle_width_pts"]})
     if not K and not P:a.post_zero_fee_maker_anchor_box("SP1_NBA","NBA",f"ZFA_SP1_{f.event_id}_{ae.token_id[-8:]}_{af.token_id[-8:]}",bC,bD,N,O,float(nb["close_ts"]),f"{f.title} [{nb['label']}]",now,prefetched_books=D,live_emit_only=True)
    else:a.post_zero_fee_maker_anchor_box("SP1_NBA","NBA",f"ZFA_SP1_{f.event_id}_{ae.token_id[-8:]}_{af.token_id[-8:]}",bC,bD,N,O,float(nb["close_ts"]),f"{f.title} [{nb['label']}]",now,prefetched_books=D)
  y=[];aq=(172800. if(a.is_sleeve_grad8_ready("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX")or not a.single_scan)else 86400.)
  for h in list(a.multi_sport_games.values()):
   if now>h.start_ts+6.5*3600.:a.multi_sport_games.pop(h.event_id,None);continue
   if a.single_scan or("fetch_json"in a.__dict__)or now>=(h.start_ts-aq):y.append(h)
  y.sort(key=lambda g:(now<(g.start_ts-9e2),abs(g.start_ts-now)))
  for h in y[:20]:
   bS=sorted({lg.token_id for lgs in h.legs_by_scope.values()for lg in lgs})
   if len(bS)<4:continue
   bd=await a.fetch_books_batch(bS,timeout=3.5);au={}
   for dt,c6 in bd.items():
    c9,_=a._best_ask_sz(c6);cm=c6.get("asks")or[];cB=sum(float(lv.get("size",.0)or.0)for lv in cm[:4]);b5=sum(float(lv.get("price",.0)or.0)*float(lv.get("size",.0)or.0)for lv in cm[:4])
    if.0<c9<1. and cB>=5. and b5>=1.:au[dt]=c9
   bp=detect_multi_sport_corridor_boxes(h,au,max_box_cost_net=1.08)
   if bp:cj=bp[0];a._record_market_telemetry(key=f"SP3_BOX_{h.event_id}",min_interval_sec=45.,now_ts=now,sig=(cj["label"],cj["box_cost_net"]),payload={"type":"MULTI_SPORT_CORRIDOR_BEST","sport":h.sport,"event_id":h.event_id,"game":h.title,"scope":cj["scope"],"in_play":bool(now>=h.start_ts),"best_label":cj["label"],"gross_box_l1":cj["box_cost_gross"],"net_box_l1":cj["box_cost_net"],"middle_pts":cj["middle_width_pts"]})
   for cb in bp:
    t,u=cb["leg_a"],cb["leg_b"];am=max(float(t.fee_rate),float(u.fee_rate));Y=.994 if am==.0 else.99
    if float(cb["box_cost_net"])>(1.045 if am==.0 else Y):continue
    aW,aX=bd.get(t.token_id),bd.get(u.token_id)
    if not aW or not aX:continue
    ct={"token_id":t.token_id,"opp_token_id":t.opp_token_id,"condition_id":t.condition_id,"side":t.side_label,"label":t.display_label,"market_id":t.market_id,"fee_rate":float(t.fee_rate),"fee_exponent":float(t.fee_exponent),"neg_risk":bool(t.neg_risk),"strike":float(t.threshold)};cu={"token_id":u.token_id,"opp_token_id":u.opp_token_id,"condition_id":u.condition_id,"side":u.side_label,"label":u.display_label,"market_id":u.market_id,"fee_rate":float(u.fee_rate),"fee_exponent":float(u.fee_exponent),"neg_risk":bool(u.neg_risk),"strike":float(u.threshold)};bH=f"SP3_{h.event_id}_{t.token_id[-8:]}_{u.token_id[-8:]}"
    if float(cb["box_cost_net"])>Y:
     if am==.0:a.post_zero_fee_maker_anchor_box("SP3_SPORTS",h.sport,f"ZFA_{bH}",ct,cu,aW,aX,float(cb["close_ts"]),f"{h.title} [{cb['label']}]",now,prefetched_books=bd)
     continue
    aD=walk_equal_shares_dominance_box(aW.get("asks")or[],aX.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["SP3_SPORTS_CORRIDOR_DOMINANCE_BOX"],fee_rate_a=float(t.fee_rate),fee_rate_b=float(u.fee_rate),fee_exponent_a=float(t.fee_exponent),fee_exponent_b=float(u.fee_exponent),max_box_cost_net=Y,min_shares=8,min_box_notional_usd=7.);bl=a.is_sleeve_grad8_ready("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX")or a._can_emit_zero_loss_math_live("SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",float(cb["close_ts"]),now);C=(.992 if bl else.99)if am==.0 else.988;ax=172800. if bl else 86400.;a2=(aD if(aD.get("filled")and float(aD["box_cost_net"])<=C)else a._walk_2l_live_clip(aW,aX,ct,cu,C));H=float(Z1(h,"start_ts",.0)or.0);at=bool(H>.0 and now>=(H-60.))
    if(not at and a2.get("filled")and float(a2["box_cost_net"])<=C and.0<(float(cb["close_ts"])-now)<=ax):bV=float(t.threshold);bW=float(u.threshold);a.emit_live_two_leg_box_candidate(sleeve_source="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",box_type="SPORTS_CORRIDOR",asset=h.sport,dedupe_key=bH,leg_a=ct,leg_b=cu,bk_a=aW,bk_b=aX,close_ts=float(cb["close_ts"]),now_ts=now,k_low=min(bV,bW),k_high=max(bV,bW),max_box_cost_override=C,extra_fields={"middle_width_pts":float(cb.get("middle_width_pts",.0)or.0),"game_start_ts":H,"in_play_sports":at})
    if aD.get("filled"):opps_out.append({"sleeve":"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX","market":f"{h.sport} {h.title}: {cb['label']} (mid={cb['middle_width_pts']}pt)","ask_vwap":round(float(aD["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(aD["box_cost_net"]),4),"l1_usd":aD["l1_usd"],"close_ts":cb["close_ts"]});await a.open_shadow_two_leg_box(sleeve="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",dedupe_key=bH,asset=h.sport,title=f"{h.sport} {h.title} [{cb['label']}]",leg_a=ct,leg_b=cu,bk_a=aW,bk_b=aX,close_ts=float(cb["close_ts"]),max_box_cost_net=Y,extra={"is_sports_corridor_box":True,"sport":h.sport,"scope":cb["scope"],"box_kind":cb["box_kind"],"middle_width_pts":cb["middle_width_pts"]})
  for c in sorted(list(a.negrisk_zero_slates.values()),key=lambda s:((float(s.end_ts)-now)>64800.,float(s.end_ts))):
   if c.end_ts<=now+60:a.negrisk_zero_slates.pop(c.event_id,None);continue
   cI=[b["yes_token"]for b in c.brackets]+[b["no_token"]for b in c.brackets];j=await a.fetch_books_batch(cI,timeout=3.5)
   if not all(b["yes_token"]in j and b["no_token"]in j for b in c.brackets):continue
   M=[a._best_ask_sz(j[b["yes_token"]])for b in c.brackets];a_=[a._best_ask_sz(j[b["no_token"]])for b in c.brackets];ce=sum(p for p,_ in M);cd=sum(p for p,_ in a_);b3=round(min(p*s for p,s in M),2);b2=round(min(p*s for p,s in a_),2);a0=round(sum(extract_best_bid(j[b["yes_token"]].get("bids")or[])[0]for b in c.brackets),4);bQ=round(sum(extract_best_bid(j[b["no_token"]].get("bids")or[])[0]for b in c.brackets),4);ad=len(c.brackets);a._record_market_telemetry(key=f"NR0_SLATE_{c.event_id}",min_interval_sec=60.,now_ts=now,sig=(round(ce,3),round(cd,3)),payload={"type":"ZERO_FEE_NEGRISK_SLATE","series":c.series_slug,"title":c.title,"tte_sec":round(c.end_ts-now,0),"n_open":ad,"sum_yes_l1":round(ce,4),"sum_yes_bids":a0,"min_yes_l1_usd":b3,"sum_no_l1":round(cd,4),"sum_no_bids":bQ,"min_no_l1_usd":b2,"no_payout":ad-1})
   if ce<=.99:
    c1=[{"token_id":b["yes_token"],"side":"YES","label":f"YES[{b['label']}]","market_id":b["market_id"],"fee_rate":float(b.get("fee_rate",.0))}for b in c.brackets];aY=walk_equal_shares_multi_leg_box([{"asks":j[b["yes_token"]].get("asks")or[],"fee_rate":float(b.get("fee_rate",.0)),"fee_exponent":float(b.get("fee_exponent",1.))}for b in c.brackets],target_budget_usd=BANKROLL_TICKETS["T1000"]["NR0_ZERO_FEE_SLATE_ARB"],guaranteed_payout_per_bundle=1.,max_bundle_cost_net=.988,min_shares=6,min_box_notional_usd=5.5)
    if aY.get("filled"):
     opps_out.append({"sleeve":"NR0_ZERO_FEE_SLATE_ARB","market":f"{c.title} (ALL {ad} YES)","ask_vwap":round(float(aY["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(aY["box_cost_net"]),4),"l1_usd":aY["l1_usd"],"close_ts":c.end_ts})
     if(ad==2 and not bool(Z1(c,"neg_risk_augmented",False))and(float(c.end_ts)-now)<=172800. and a._can_emit_zero_loss_math_live("XV_SUBSET_NO_2LEG_BOX",float(c.end_ts),now)):a4,a6=c.brackets[0],c.brackets[1];a.emit_live_two_leg_box_candidate(sleeve_source="XV_SUBSET_NO_2LEG_BOX",box_type="NEGRISK_2LEG",asset=c.series_slug.upper(),dedupe_key=f"NR0_Y_{c.event_id}",leg_a={"token_id":a4["yes_token"],"opp_token_id":a4["no_token"],"condition_id":str(a4.get("condition_id")or""),"side":"YES","label":f"YES[{a4['label']}]","market_id":a4["market_id"],"fee_rate":float(a4.get("fee_rate",.0)),"fee_exponent":float(a4.get("fee_exponent",1.)),"neg_risk":True,"strike":1e2},leg_b={"token_id":a6["yes_token"],"opp_token_id":a6["no_token"],"condition_id":str(a6.get("condition_id")or""),"side":"YES","label":f"YES[{a6['label']}]","market_id":a6["market_id"],"fee_rate":float(a6.get("fee_rate",.0)),"fee_exponent":float(a6.get("fee_exponent",1.)),"neg_risk":True,"strike":1e2},bk_a=j[a4["yes_token"]],bk_b=j[a6["yes_token"]],close_ts=float(c.end_ts),now_ts=now,extra_fields={"sub_sleeve":"NR0_2LEG_CLOSED_PARTITION","neg_risk_augmented":False,"event_id":str(c.event_id)})
     elif(3<=ad<=12 and not bool(Z1(c,"neg_risk_augmented",False))and(float(c.end_ts)-now)<=86400. and a._can_emit_zero_loss_math_live("NR0_ZERO_FEE_SLATE_ARB",float(c.end_ts),now)):
      bA=a.negrisk_convert_slates.get(c.event_id)
      if bA is None or bool(bA.is_closed_convert_safe):
       aH=[{"token_id":str(b["yes_token"]),"market_id":str(b["market_id"]),"condition_id":str(b.get("condition_id")or""),"ask_px":float(M[idx][0]),"ask_size":float(M[idx][1]),"fee_rate":float(b.get("fee_rate",.0)),"fee_exponent":float(b.get("fee_exponent",1.)),"neg_risk":True,"side":"YES","role":f"NR0_YES_{idx}","label":f"YES[{b['label']}]"}for idx,b in enumerate(c.brackets)]
       if all(.0<x["ask_px"]<1. and x["ask_size"]>=5. for x in aH):a.emit_live_special_v2_box_candidate(box_type="MULTI_LEG_BUNDLE",sleeve_source="NR0_ZERO_FEE_SLATE_ARB",asset=c.series_slug.upper(),dedupe_key=f"NR0_Y{ad}_{c.event_id}",close_ts=float(c.end_ts),now_ts=now,payload={"legs":aH,"box_cost_net":round(float(aY["box_cost_net"]),6),"cost_per_share":round(float(aY["box_cost_net"]),6),"max_box_cost_net":.988,"max_fillable_shares":min(float(x["ask_size"])for x in aH),"neg_risk":True,"leg_a_fee_rate":max((float(x["fee_rate"])for x in aH),default=.0),"leg_b_fee_rate":.0})
     await a.open_shadow_multi_leg_bundle("NR0_ZERO_FEE_SLATE_ARB",f"NR0_Y_{c.event_id}",c.series_slug.upper(),f"{c.title} [All-YES Partition]",c1,j,c.end_ts,1.,.988,{"is_multi_leg_bundle":True,"guaranteed_payout":1.})
   elif cd<=(ad-1)-.01:
    av=float(ad-1);c0=[{"token_id":b["no_token"],"side":"NO","label":f"NO[{b['label']}]","market_id":b["market_id"],"fee_rate":float(b.get("fee_rate",.0))}for b in c.brackets];aC=walk_equal_shares_multi_leg_box([{"asks":j[b["no_token"]].get("asks")or[],"fee_rate":float(b.get("fee_rate",.0)),"fee_exponent":float(b.get("fee_exponent",1.))}for b in c.brackets],target_budget_usd=BANKROLL_TICKETS["T1000"]["NR0_ZERO_FEE_SLATE_ARB"],guaranteed_payout_per_bundle=av,max_bundle_cost_net=round(av-.012,4),min_shares=6,min_box_notional_usd=5.5)
    if aC.get("filled"):
     opps_out.append({"sleeve":"NR0_ZERO_FEE_SLATE_ARB","market":f"{c.title} (ALL {ad} NO)","ask_vwap":round(float(aC["box_cost_net"])/av,4),"p_model":1.,"net_edge":round((av-float(aC["box_cost_net"]))/av,4),"l1_usd":aC["l1_usd"],"close_ts":c.end_ts})
     if(float(c.end_ts)-now)<=172800.:
      if ad==2 and a._can_emit_zero_loss_math_live("XV_SUBSET_NO_2LEG_BOX",float(c.end_ts),now):a3,a5=c.brackets[0],c.brackets[1];a.emit_live_two_leg_box_candidate(sleeve_source="XV_SUBSET_NO_2LEG_BOX",box_type="NEGRISK_2LEG",asset=c.series_slug.upper(),dedupe_key=f"NR0_N_{c.event_id}",leg_a={"token_id":a3["no_token"],"opp_token_id":a3["yes_token"],"condition_id":str(a3.get("condition_id")or""),"side":"NO","label":f"NO[{a3['label']}]","market_id":a3["market_id"],"fee_rate":float(a3.get("fee_rate",.0)),"fee_exponent":float(a3.get("fee_exponent",1.)),"neg_risk":True,"strike":1e2},leg_b={"token_id":a5["no_token"],"opp_token_id":a5["yes_token"],"condition_id":str(a5.get("condition_id")or""),"side":"NO","label":f"NO[{a5['label']}]","market_id":a5["market_id"],"fee_rate":float(a5.get("fee_rate",.0)),"fee_exponent":float(a5.get("fee_exponent",1.)),"neg_risk":True,"strike":1e2},bk_a=j[a3["no_token"]],bk_b=j[a5["no_token"]],close_ts=float(c.end_ts),now_ts=now,extra_fields={"sub_sleeve":"NR2_MUTUALLY_EXCLUSIVE_NO_PAIRS","neg_risk_augmented":bool(Z1(c,"neg_risk_augmented",False)),"event_id":str(c.event_id)})
      elif 3<=ad<=15 and a._can_emit_zero_loss_math_live("NR0_ZERO_FEE_SLATE_ARB",float(c.end_ts),now):
       ap=a.negrisk_convert_slates.get(c.event_id)
       if ap is not None and ap.is_closed_convert_safe:bB=aC.get("leg_walks")or[];db={"mode":"NR2_PURE_CASH_CONVERT","shares":aC["shares"],"net_edge_per_share":round((av-float(aC["box_cost_net"]))/av,5),"no_legs":[{"token_id":b_z["no_token"],"bracket":b_z,"walk":(bB[idx_z]if idx_z<len(bB)else{"worst_px":a._best_ask_sz(j[b_z["no_token"]])[0]})}for idx_z,b_z in enumerate(ap.brackets)],"yes_sell_legs":[],"retained_free_yes_brackets":[]};a.emit_live_negrisk_convert_candidate(sleeve_source="NR0_ZERO_FEE_SLATE_ARB",spec=ap,dedupe_key=f"NR0_N{ad}_{c.event_id}",arb_hit=db,books_by_token=j,now_ts=now)
     await a.open_shadow_multi_leg_bundle("NR0_ZERO_FEE_SLATE_ARB",f"NR0_N_{c.event_id}",c.series_slug.upper(),f"{c.title} [All-NO Partition]",c0,j,c.end_ts,av,round(av-.012,4),{"is_multi_leg_bundle":True,"guaranteed_payout":av})
   if a0>=1.004:await a.execute_ctf_overround_mint_sell(dedupe_key=f"CTF_OVR_NR_{c.event_id}",asset=c.series_slug.upper(),title=f"{c.title} NegRisk Overround Mint-Sell",legs_bids_spec=[{"bids":j[b["yes_token"]].get("bids")or[],"fee_rate":float(b.get("fee_rate",.0)),"fee_exponent":float(b.get("fee_exponent",1.))}for b in c.brackets],close_ts=c.end_ts,min_net_proceeds_per_set=1.004,opps_out=opps_out,extra={"overround_kind":"NEGRISK_SLATE","series":c.series_slug,"event_id":c.event_id})
  if a.zerofee_general_binaries and(a.single_scan or(now-float(a.__dict__.get("_last_zf_rest_c1_scan_ts")or.0))>=12.):
   a.__dict__["_last_zf_rest_c1_scan_ts"]=now;bx=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes")or{}
   if bool(bx.get("enable_zerofee1_mergeable_sweeper",True)):
    bv=max(.001,float(bx.get("zerofee1_min_net_edge_bps",15.)or 15.)/1e4);bG=round(1.-bv,4);ay=[r_zf for r_zf in a.zerofee_general_binaries[:80]if float(r_zf.get("end_ts")or.0)>now+65.]
    if ay:
     bO=[t_zf for r_zf in ay for t_zf in(str(r_zf.get("yes_token_id")or r_zf.get("yes_token")or""),str(r_zf.get("no_token_id")or r_zf.get("no_token")or""))if t_zf];bf=await a.fetch_books_batch(bO,timeout=3.)
     for F in ay:
      b8=str(F.get("yes_token_id")or F.get("yes_token")or"");b7=str(F.get("no_token_id")or F.get("no_token")or"");bb,a9=bf.get(b8),bf.get(b7)
      if not bb or not a9:continue
      if a._unchanged_tob_skip(f"ZF_C1_{F['market_id']}",bb,a9,now,ttl_sec=10.):continue
      cM,c_=a._best_ask_sz(bb);cK,cZ=a._best_ask_sz(a9)
      if cM>=1. or cK>=1. or c_<5. or cZ<5.:continue
      bK=float(F.get("fee_rate")or.0);cl=bG if(bK<=1e-9 and not bool(F.get("neg_risk")))else.99
      if(cM+cK)>cl+.002:continue
      cL=("ZEROFEE1_C1_COMPLETE_SET"if(bK<=1e-9 and not bool(F.get("neg_risk")))else"C1_BINARY_COMPLETE_SET");a.emit_live_two_leg_box_candidate(box_type="COMPLETE_SET",sleeve_source=cL,asset=str(F.get("asset")or"ZEROFEE"),dedupe_key=f"C1V2_{F['market_id']}",leg_a={"token_id":b8,"opp_token_id":b7,"label":"YES","side":"YES","market_id":str(F["market_id"]),"condition_id":str(F["condition_id"]),"fee_rate":bK,"fee_exponent":float(F.get("fee_exponent")or 1.),"neg_risk":bool(F.get("neg_risk")),"end_ts":float(F["end_ts"]),"volume_24hr":float(F.get("volume_24hr")or.0)},leg_b={"token_id":b7,"opp_token_id":b8,"label":"NO","side":"NO","market_id":str(F["market_id"]),"condition_id":str(F["condition_id"]),"fee_rate":bK,"fee_exponent":float(F.get("fee_exponent")or 1.),"neg_risk":bool(F.get("neg_risk")),"end_ts":float(F["end_ts"]),"volume_24hr":float(F.get("volume_24hr")or.0)},bk_a=bb,bk_b=a9,close_ts=float(F["end_ts"]),now_ts=now,max_box_cost_override=cl,extra_fields={"sub_sleeve":cL,"volume_24hr":float(F.get("volume_24hr")or.0)})
  l=[s for s in a.negrisk_convert_slates.values()if s.end_ts>now+60]
  if len(l)>72 and not a.single_scan and"fetch_json"not in a.__dict__:l.sort(key=lambda s:(not bool(s.is_closed_convert_safe),float(s.end_ts)));U=l[36:];bL=int(a.__dict__.get("_nrc_rot_cursor",0)or 0)%len(U);b4=(U[bL:bL+36]+U[:max(0,bL+36-len(U))])[:36];a.__dict__["_nrc_rot_cursor"]=(bL+36)%len(U);l=l[:36]+b4
  if l:
   aV=[]
   for cQ in l:
    for cN in cQ.brackets:
     aV.append(cN["no_token"])
     if cQ.is_closed_convert_safe:aV.append(cN["yes_token"])
   n=await a.fetch_books_batch(aV,timeout=3.5);J={}
   for dq,dc in n.items():
    cc,cS=a._best_ask_sz(dc)
    if cc<1. and cS>=5. and cc*cS>=1.:J[dq]=cc
   for bN,d in enumerate(l):
    if(bN&7)==7:await asyncio.sleep(0)
    az=detect_negrisk_no_pair_boxes(d,J,max_box_cost_net=1.04)
    if az:c5=az[0];a._record_market_telemetry(key=f"NRCONV_2L_{d.event_id}",min_interval_sec=60.,now_ts=now,sig=(c5["label"],c5["box_cost_net"]),payload={"type":"NEGRISK_NO_PAIR_BEST","event_id":d.event_id,"title":d.title[:80],"augmented":d.neg_risk_augmented,"net_box_l1":c5["box_cost_net"],"label":c5["label"]})
    for pa in az:
     v,w=pa["bracket_a"],pa["bracket_b"];Z=max(float(v["fee_rate"]),float(w["fee_rate"]));bm=.992 if Z==.0 else.988;aM,aN=n.get(v["no_token"]),n.get(w["no_token"])
     if not aM or not aN:continue
     b9={"token_id":v["no_token"],"opp_token_id":v["yes_token"],"condition_id":v["condition_id"],"side":"NO","label":f"NO[{v['label']}]","market_id":v["market_id"],"fee_rate":float(v["fee_rate"]),"fee_exponent":float(v["fee_exponent"]),"neg_risk":True,"strike":1e2};ca={"token_id":w["no_token"],"opp_token_id":w["yes_token"],"condition_id":w["condition_id"],"side":"NO","label":f"NO[{w['label']}]","market_id":w["market_id"],"fee_rate":float(w["fee_rate"]),"fee_exponent":float(w["fee_exponent"]),"neg_risk":True,"strike":1e2}
     if float(pa["box_cost_net"])>bm:
      if Z==.0 and float(pa["box_cost_net"])<=1.035 and v["market_id"]!=w["market_id"]:a.post_zero_fee_maker_anchor_box("NEGRISK_NO_PAIR","NEGRISK",f"ZF_NRPAIR_{d.event_id}_{v['market_id']}_{w['market_id']}",b9,ca,aM,aN,float(d.end_ts),f"{d.title[:50]}: {pa['label']}",now,prefetched_books=n)
      continue
     bt=walk_equal_shares_dominance_box(aM.get("asks")or[],aN.get("asks")or[],target_budget_usd=BANKROLL_TICKETS["T1000"]["NR_CONV_NO_BASKET_ARB"],fee_rate_a=float(v["fee_rate"]),fee_rate_b=float(w["fee_rate"]),fee_exponent_a=float(v["fee_exponent"]),fee_exponent_b=float(w["fee_exponent"]),max_box_cost_net=bm,min_shares=5,min_box_notional_usd=4.85)
     if bt.get("filled"):
      cr=f"NRCONV_2L_{d.event_id}_{v['market_id']}_{w['market_id']}";opps_out.append({"sleeve":"NR_CONV_NO_BASKET_ARB","market":f"{d.title[:50]}: {pa['label']}","ask_vwap":round(float(bt["box_cost_net"]),4),"p_model":1.,"net_edge":round(1.-float(bt["box_cost_net"]),4),"l1_usd":bt["l1_usd"],"close_ts":d.end_ts})
      if(d.end_ts-now)<=172800. and float(bt["box_cost_net"])<=(.992 if Z==.0 else.988):a.emit_live_two_leg_box_candidate(sleeve_source="XV_SUBSET_NO_2LEG_BOX",box_type="NEGRISK_2LEG",asset="NEGRISK",dedupe_key=cr,leg_a=b9,leg_b=ca,bk_a=aM,bk_b=aN,close_ts=float(d.end_ts),now_ts=now,max_box_cost_override=(.992 if Z==.0 else.988),extra_fields={"sub_sleeve":"NR2_MUTUALLY_EXCLUSIVE_NO_PAIRS","neg_risk_augmented":bool(Z1(d,"neg_risk_augmented",False)),"event_id":str(d.event_id)})
      await a.open_shadow_two_leg_box(sleeve="NR_CONV_NO_BASKET_ARB",dedupe_key=cr,asset="NEGRISK",title=f"{d.title} [{pa['label']}]",leg_a=b9,leg_b=ca,bk_a=aM,bk_b=aN,close_ts=float(d.end_ts),max_box_cost_net=bm,extra={"is_negrisk_no_pair_box":True,"event_id":d.event_id,"neg_risk_augmented":d.neg_risk_augmented})
    if d.is_closed_convert_safe:
     bg=detect_negrisk_convert_positions_arbs(d,n,target_budget_usd=BANKROLL_TICKETS["T1000"]["NR_CONV_NO_BASKET_ARB"],min_net_edge_per_share=.005,min_shares=8)
     if bg:cf=bg[0];a._record_market_telemetry(key=f"NRCONV_M_{d.event_id}",min_interval_sec=60.,now_ts=now,sig=(cf["m_no_legs"],cf["net_edge_per_share"]),payload={"type":"NEGRISK_CONVERT_ARB_SNAP","event_id":d.event_id,"title":d.title[:80],"m_no_legs":cf["m_no_legs"],"n_total":cf["n_total"],"net_edge_per_share":cf["net_edge_per_share"],"shares":cf["shares"]});await a.execute_negrisk_convert_positions_arb(d,cf,n,opps_out)
     X=(all(float(b.get("fee_rate",.0)or.0)<=1e-9 for b in d.brackets)and(d.end_ts-now)<=172800.);bz=detect_nr2_convert_no_subset_arbs(d,n,target_budget_usd=BANKROLL_TICKETS["T1000"]["NR2_CONVERT_NO_SUBSET_ARB"],min_edge_pure_cash=.0045 if X else.01,min_edge_with_yes_sell=.008 if X else.015,min_shares=5 if X else 6)
     if bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_nr_m1_dead_seed_fanout",True)):
      V=set(a.__dict__.get("_ws_dead_q_by_event",{}).get(d.event_id)or())
      for cJ in d.brackets:
       cE=str(cJ.get("market_id")or"");aF=a.uma_onchain_cache.get(cE)
       if(aF is not None and Z0(aF[1],Mapping)and aF[1].get("verified")is True and str(aF[1].get("win_label")or"").upper()=="NO"):V.add(int(cJ["question_index"]))
      if V:
       W=detect_nr_m1_dead_seed_fanout(d,V,n,fee_bips=int(Z1(d,"fee_bips",0)or 0),min_shares=5.,min_net_edge_usd=.0035)
       if W is not None:a.emit_live_negrisk_convert_candidate(sleeve_source="NR_M1_DEAD_SEED_OVERROUND",spec=d,dedupe_key=f"NRM1_SLATE_{d.event_id}_Q{W['dead_question_index']}",arb_hit=W,books_by_token=n,now_ts=now,fee_bips=int(Z1(d,"fee_bips",0)or 0))
     try:
      from src.polymarket_research.riskless_machine_gun_engine import detect_nr3_synthetic_all_yes_overround as ag;ak=ag(d,n,target_budget_usd=30.,min_net_edge_per_set=.008,min_shares=5)
      if ak is not None:opps_out.append({"sleeve":"NR2_CONVERT_NO_SUBSET_ARB","market":f"{d.title[:50]} [NR3 All-YES Overround]","ask_vwap":round(max(.01,1.-float(ak["net_edge_per_share"])),4),"p_model":1.,"net_edge":ak["net_edge_per_share"],"l1_usd":ak["l1_usd"],"close_ts":d.end_ts});a.emit_live_negrisk_convert_candidate(sleeve_source="NR2_CONVERT_NO_SUBSET_ARB",spec=d,dedupe_key=f"NR3_OVR_{d.event_id}",arb_hit=ak,books_by_token=n,now_ts=now)
     except Z5:pass
     if bz:b_=bz[0];a._record_market_telemetry(key=f"NR2_SUB_{d.event_id}",min_interval_sec=60.,now_ts=now,sig=(b_["m_no_legs"],b_["net_edge_per_share"],b_["retained_tail_count"]),payload={"type":"NR2_SUBSET_CONVERT_SNAP","event_id":d.event_id,"title":d.title[:80],"m_no_legs":b_["m_no_legs"],"n_total":b_["n_total"],"retained_tail_count":b_["retained_tail_count"],"net_edge_per_share":b_["net_edge_per_share"]});await a.execute_nr2_subset_convert_arb(d,b_,n,opps_out)
 _scan_frontier_v2_sleeves=_bind_a124_method(_a124__scan_frontier_v2_sleeves,"_scan_frontier_v2_sleeves");_scan_frontier_v3_sleeves=_bind_a124_method(_a124__scan_frontier_v3_sleeves,"_scan_frontier_v3_sleeves")
 async def _scan_multisport_novel_polytopes_and_corners(h,opps_out,raw_events,bks,asks,now):
  g=[]
  for N in raw_events:
   for m in N.get("markets")or():
    if m.get("closed")or m.get("archived")or m.get("negRisk"):continue
    K=f"{m.get('question')or''} {m.get('sportsMarketType')or''}".lower()
    if any(k in K for k in("corner","method","ko/tko","submission","go the distance","goes the distance","round","-2.5","under 3.5","first to score","first goal","leading after","over/under 0.5","o/u 0.5")):g.extend(_parse_clob_tokens(m))
  i=[t for t in sorted(set(g))if t not in bks]
  if i:l=await h.fetch_books_batch(i[:96],timeout=3.);bks={**bks,**l};asks={t:p for t,O in bks.items()for p,s in[h._best_ask_sz(O)]if p<1. and p*s>=8.}
  if not bks and not asks:return
  c=[];a=set()
  if asks:
   for r in scan_soc_corner_dominance_pairs(raw_events,asks,max_box_cost_net=.988):u,v=r["leg_a"],r["leg_b"];I=(str(u.get("market_id")or""),str(v.get("market_id")or""),str(u.get("token_id")or""),str(v.get("token_id")or""));a.add(I);c.append({"sleeve":"SOC_CORNERS","label":r["label"],"leg_a":u,"leg_b":v,"close_ts":now+7200.})
  if raw_events and bks:
   b=normalize_universe_to_canonical_markets(raw_events,skip_closed_non_disputed=True);n={m.market_id:m for m in b};q=build_instrument_order_books(b,bks,default_fetch_ts=now)
   for j in detect_all_novel_polymarket_2leg_polytopes(b,q):
    if j.edge_proof_status!="VERIFIED_MATHEMATICAL"or not j.proof.is_mathematically_proven_arb:continue
    if len(j.structure.legs)!=2 or float(j.proof.min_state_net_payoff_usd)<=.0:continue
    e,f=j.structure.legs[0],j.structure.legs[1]
    if not e.market_id or not f.market_id or e.market_id==f.market_id:continue
    M=(str(e.market_id),str(f.market_id),str(e.instrument_id),str(f.instrument_id));z=(str(f.market_id),str(e.market_id),str(f.instrument_id),str(e.instrument_id))
    if M in a or z in a:continue
    a.add(M);G,H=n.get(e.market_id),n.get(f.market_id);J=str(j.sub_type or"");A=("UFC_POLYTOPE"if J.startswith("UFC_")else"ESP_BO5_POLYTOPE"if J=="ESP_BO5_POLYTOPE"else"CANCEL_ASYM_BOX"if J.startswith("CANCEL_ASYM_")else"SOC_CORNERS"if J.startswith("SOC_CORNERS")else"POLYTOPE_2LEG");d=[float(m.end_ts)for m in(G,H)if m is not None and m.end_ts and float(m.end_ts)>now];o=min(d)if d else(now+7200.);c.append({"sleeve":A,"label":str(j.title_summary or J),"leg_a":{"token_id":str(e.instrument_id),"market_id":str(e.market_id),"condition_id":G.condition_id if G else"","fee_rate":round((G.fee_rate_bps/1e4)if G else.0,6),"fee_exponent":float(G.fee_exponent if G else 1.)},"leg_b":{"token_id":str(f.instrument_id),"market_id":str(f.market_id),"condition_id":H.condition_id if H else"","fee_rate":round((H.fee_rate_bps/1e4)if H else.0,6),"fee_exponent":float(H.fee_exponent if H else 1.)},"close_ts":o})
  for x in c[:12]:
   D,E=x["leg_a"],x["leg_b"];B,C=bks.get(D["token_id"]),bks.get(E["token_id"])
   if not B or not C or D.get("market_id")==E.get("market_id"):continue
   F=str(x["sleeve"]);y=BANKROLL_TICKETS["T1000"].get(F,BANKROLL_TICKETS["T1000"]["LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX"]);w=walk_equal_shares_dominance_box(B.get("asks")or[],C.get("asks")or[],y,float(D.get("fee_rate",.0)),float(E.get("fee_rate",.0)),fee_exponent_a=float(D.get("fee_exponent",1.)),fee_exponent_b=float(E.get("fee_exponent",1.)),max_box_cost_net=.988,min_shares=6,min_box_notional_usd=5.5)
   if w.get("filled"):
    L=f"{F}_{D['market_id']}_{E['market_id']}";opps_out.append({"sleeve":F,"market":x["label"],"ask_vwap":w["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(w["box_cost_net"]),4),"l1_usd":w["l1_usd"],"close_ts":x["close_ts"]})
    if(Z2(h,"_can_emit_zero_loss_math_live")and Z2(h,"emit_live_two_leg_box_candidate")and h._can_emit_zero_loss_math_live(F,float(x["close_ts"]),now)and D.get("market_id")!=E.get("market_id")and.0<(float(x["close_ts"])-now)<=604800.):h.emit_live_two_leg_box_candidate(sleeve_source=F,box_type="POLYTOPE_2LEG",asset=F,dedupe_key=L,leg_a=D,leg_b=E,bk_a=B,bk_b=C,close_ts=float(x["close_ts"]),now_ts=now,k_low=1e2,k_high=1e2)
    await h.open_shadow_two_leg_box(F,L,F,x["label"],D,E,B,C,float(x["close_ts"]),.988,{"is_two_leg_box":True})
 async def _scan_frontier_v4_sleeves(a,opps_out,now):
  y=[];a.subperiod_freeze_tracker.prune(now);a.score_confirm_tracker.prune(now);h=[]
  if any((lat.end_ts-3.5*3600.)<=now<=(lat.end_ts+2.5*3600.)for lat in a.soc2_lattices.values()):h.append("SOCCER")
  if any((b.sport=="NFL"and(b.start_ts-9e2)<=now<=(b.start_ts+6.*3600.))for b in a.aff1_bundles.values())or any((sl.kickoff_ts-9e2)<=now<=(sl.kickoff_ts+6.*3600.)for sl in a.nfl_prop_slates.values()):h.append("NFL")
  if any((b.sport=="CFB"and(b.start_ts-9e2)<=now<=(b.start_ts+6.*3600.))for b in a.aff1_bundles.values()):h.append("CFB")
  Q=[sp_k for sp_k in h if sp_k not in a.live_multisport_boards or(now-a.live_multisport_boards[sp_k][0])>=20.]
  if Q:
   a4=await asyncio.gather(*(asyncio.to_thread(fetch_espn_multisport_board_sync,sp_k)for sp_k in Q))
   for sp_k,bu in zip(Q,a4):a.live_multisport_boards[sp_k]=(now,bu)
  U=[b for b in a.aff1_bundles.values()if b.settle_est_ts>now+120.]
  if U:
   aR={t for b in U for t in([tk for m in b.markets for tk in(m.tok_0,m.tok_1)]+([str(b.overtime_yes_leg["token_id"])]if b.overtime_yes_leg else[])+[tk for fp in b.first_passage_markets for tk in(fp.away_token,fp.home_token)])if t};l=await a.fetch_books_batch(sorted(aR),timeout=3.5)if aR else{};aQ={t:p for t,bk in l.items()for p,s in[a._best_ask_sz(bk)]if p<1. and p*s>=8.}
   for b in U:
    for bg in detect_sum1_frechet_triangles(b,aQ,max_3leg_cost_net=.99):
     a0=bg["legs"]
     if not all(x["token_id"]in l for x in a0):continue
     bs=f"SUM1_{b.event_id}_{'_'.join(str(x['token_id'])[-6:]for x in a0)}";a2=walk_equal_shares_multi_leg_box([{"asks":l[x["token_id"]].get("asks")or[],"fee_rate":float(x["fee_rate"]),"fee_exponent":float(x["fee_exponent"])}for x in a0],BANKROLL_TICKETS["T1000"]["SUM1_FRECHET_SUM_TRIANGLES"],1.,.99,min_shares=6,min_box_notional_usd=5.5)
     if a2.get("filled"):opps_out.append({"sleeve":"SUM1_FRECHET_SUM_TRIANGLES","market":bg["label"],"ask_vwap":a2["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a2["box_cost_net"]),4),"l1_usd":a2["l1_usd"],"close_ts":bg["close_ts"]});await a.open_shadow_multi_leg_bundle("SUM1_FRECHET_SUM_TRIANGLES",bs,b.sport,bg["label"],a0,l,float(bg["close_ts"]),1.,.99,{"is_multi_leg_bundle":True,"guaranteed_payout":1.,"mode":bg["mode"]})
    j=None;A=""
    if b.sport=="NBA"and a.live_nba_board:
     ay=a.nba_games.get(b.event_id);O=match_nba_live_game(ay,a.live_nba_board)if ay is not None else None
     if O is not None and O[0].state in("in","post"):
      A=str(O[0].game_id or"")
      if A:
       a9=a.nba_ext_summary_cache.get(A)
       if a9 is not None and(now-a9[0])<15.:j=a9[1]
       else:
        try:bt,bl=await asyncio.to_thread(fetch_espn_nba_full_summary_sync,A);a.nba_boxscore_cache[A]=(now,bt);a.nba_ext_summary_cache[A]=(now,bl);j=bl
        except Z5:j=None
    elif b.sport in("NFL","CFB")and b.sport in a.live_multisport_boards:
     for v in a.live_multisport_boards[b.sport][1]:
      if v.start_ts>0 and b.start_ts>0 and abs(v.start_ts-b.start_ts)>10.*3600.:continue
      ba=_teams_match_fuzzy(b.away_team,v.away_name)and _teams_match_fuzzy(b.home_team,v.home_name);ac=_teams_match_fuzzy(b.away_team,v.home_name)and _teams_match_fuzzy(b.home_team,v.away_name)
      if ba and ac:continue
      if ba or ac:A=v.game_id;bw=dict(v.linescores_home if ac else v.linescores_away);bx=dict(v.linescores_away if ac else v.linescores_home);j={"state":v.state,"completed":v.completed,"is_halftime":v.is_halftime,"period":v.period,"clock_sec":v.clock_sec,"away_score":v.home_score if ac else v.away_score,"home_score":v.away_score if ac else v.home_score,"linescores":{"away":bw,"home":bx}};break
    if j:
     aK=evaluate_aff1_frozen_subperiod_opportunities(b,j,aQ,a.subperiod_freeze_tracker,now,espn_game_id=A,max_2leg_cost_net=1.035,max_3leg_cost_net=.99);aF=bool(j.get("is_halftime"))or float(j.get("clock_sec")or.0)<=.01
     for ah in aK["two_leg_boxes"]:
      R,S=ah["leg_a"],ah["leg_b"];am,an=l.get(R["token_id"]),l.get(S["token_id"])
      if not am or not an:continue
      aV=f"AFF1_2L_{b.event_id}_{R['token_id'][-8:]}_{S['token_id'][-8:]}"
      if float(ah["box_cost_net"])>.992:
       if(aF and not bool(j.get("completed"))and float(ah["box_cost_net"])<=1.035 and max(float(R.get("fee_rate",.0)),float(S.get("fee_rate",.0)))==.0):a.post_zero_fee_maker_anchor_box("AFF1_DEADBALL",str(b.sport),f"ZF_{aV}",R,S,am,an,float(ah["close_ts"]),str(ah["label"]),now,prefetched_books=l)
       continue
      aN=walk_equal_shares_dominance_box(am.get("asks")or[],an.get("asks")or[],BANKROLL_TICKETS["T1000"]["AFF1_FROZEN_SUBPERIOD_COLLAPSE"],float(R["fee_rate"]),float(S["fee_rate"]),fee_exponent_a=float(R["fee_exponent"]),fee_exponent_b=float(S["fee_exponent"]),max_box_cost_net=.992,min_shares=6,min_box_notional_usd=5.5)
      if aN.get("filled"):
       opps_out.append({"sleeve":"AFF1_FROZEN_SUBPERIOD_COLLAPSE","market":ah["label"],"ask_vwap":aN["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(aN["box_cost_net"]),4),"l1_usd":aN["l1_usd"],"close_ts":ah["close_ts"]})
       if(a._can_emit_zero_loss_math_live("AFF1_FROZEN_SUBPERIOD_COLLAPSE",float(ah["close_ts"]),now)and float(aN["box_cost_net"])<=.988 and.0<(float(ah["close_ts"])-now)<=86400.):a.emit_live_two_leg_box_candidate(sleeve_source="AFF1_FROZEN_SUBPERIOD_COLLAPSE",box_type="SPORTS_CORRIDOR",asset=b.sport,dedupe_key=aV,leg_a=R,leg_b=S,bk_a=am,bk_b=an,close_ts=float(ah["close_ts"]),now_ts=now,k_low=float(R.get("strike")or 1e2),k_high=float(S.get("strike")or 101.))
       await a.open_shadow_two_leg_box("AFF1_FROZEN_SUBPERIOD_COLLAPSE",aV,b.sport,ah["label"],R,S,am,an,float(ah["close_ts"]),.992,{"is_two_leg_box":True,"mode":ah["mode"],"middle_width":ah["middle_width"]})
     for bf in aK["three_leg_boxes"]:
      bc=bf["legs"]
      if not all(x["token_id"]in l for x in bc):continue
      bo=f"AFF1_3L_{b.event_id}_{'_'.join(str(x['token_id'])[-6:]for x in bc)}";a1=walk_equal_shares_multi_leg_box([{"asks":l[x["token_id"]].get("asks")or[],"fee_rate":float(x["fee_rate"]),"fee_exponent":float(x["fee_exponent"])}for x in bc],BANKROLL_TICKETS["T1000"]["AFF1_FROZEN_SUBPERIOD_COLLAPSE"],1.,.99,min_shares=6,min_box_notional_usd=5.5)
      if a1.get("filled"):opps_out.append({"sleeve":"AFF1_FROZEN_SUBPERIOD_COLLAPSE","market":bf["label"],"ask_vwap":a1["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a1["box_cost_net"]),4),"l1_usd":a1["l1_usd"],"close_ts":bf["close_ts"]});await a.open_shadow_multi_leg_bundle("AFF1_FROZEN_SUBPERIOD_COLLAPSE",bo,b.sport,bf["label"],bc,l,float(bf["close_ts"]),1.,.99,{"is_multi_leg_bundle":True,"guaranteed_payout":1.,"mode":bf["mode"]})
     for by in aK["single_leg_locks"]:bp=f"AFF1_LK_{b.event_id}_{by['market_id']}";y.append({**by,"sleeve":"AFF1_FROZEN_SUBPERIOD_COLLAPSE","asset":b.sport,"dedupe_key":bp,"max_eff_px":.988,"title":Z1(b,"title",""),"rules_text":Z1(b,"rules_text","")})
  aJ=a.live_multisport_boards["SOCCER"][1]if"SOCCER"in a.live_multisport_boards else[]
  if aJ:
   for lat in a.soc2_lattices.values():
    if(lat.end_ts+7200.)<=now:continue
    for bA in evaluate_soc2_dead_score_no_locks(lat,aJ,a.score_confirm_tracker,now):br=f"SOC2_NO_{bA['market_id']}";y.append({**bA,"sleeve":"SOC2_EXACT_SCORE_2D_LATTICE","asset":"SOCCER","dedupe_key":br,"max_eff_px":.986,"title":Z1(lat,"title",""),"rules_text":Z1(lat,"rules_text","")})
  ab=[lat for lat in a.soc2_lattices.values()if lat.end_ts>now+120.][:10]
  if ab:
   aI=sorted({str(lg["token_id"])for lat in ab for lg in lat.matrix_legs if lg.get("token_id")}|{str(t_cv)for lat in ab if lat.convert_spec is not None for b_cv in lat.convert_spec.brackets for t_cv in(b_cv.get("no_token"),b_cv.get("yes_token"))if t_cv});u=await a.fetch_books_batch(aI,timeout=3.5)if aI else{};a8={t:p for t,bk in u.items()for p,s in[a._best_ask_sz(bk)]if p<1. and p*s>=8.}
   for lat in ab:
    aX=detect_soc2_lattice_boxes_and_converts(lat,u,a8,max_2leg_cost_net=.99,max_3leg_cost_net=.988,target_budget_usd=BANKROLL_TICKETS["T1000"]["SOC2_EXACT_SCORE_2D_LATTICE"])
    for aa in aX["matrix_boxes"]:
     at=aa["legs"]
     if int(aa["n_legs"])==2:
      az,aA=at[0],at[1];aY,aZ=u.get(az["token_id"]),u.get(aA["token_id"])
      if not aY or not aZ:continue
      bj=f"SOC2_2L_{lat.exact_event_id}_{az['token_id'][-8:]}_{aA['token_id'][-8:]}";a7=walk_equal_shares_dominance_box(aY.get("asks")or[],aZ.get("asks")or[],BANKROLL_TICKETS["T1000"]["SOC2_EXACT_SCORE_2D_LATTICE"],float(az["fee_rate"]),float(aA["fee_rate"]),fee_exponent_a=float(az.get("fee_exponent",1.)),fee_exponent_b=float(aA.get("fee_exponent",1.)),max_box_cost_net=.99,min_shares=6,min_box_notional_usd=5.5)
      if a7.get("filled"):
       opps_out.append({"sleeve":"SOC2_EXACT_SCORE_2D_LATTICE","market":f"{lat.title}: {aa['label']}","ask_vwap":a7["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a7["box_cost_net"]),4),"l1_usd":a7["l1_usd"],"close_ts":aa["close_ts"]})
       if(bool(aa.get("exhaustive_partition_verified"))and a._can_emit_zero_loss_math_live("SOC2_EXACT_SCORE_2D_LATTICE",float(aa["close_ts"]),now)and az.get("market_id")!=aA.get("market_id")and float(a7["box_cost_net"])<=.988 and.0<(float(aa["close_ts"])-now)<=172800.):a.emit_live_two_leg_box_candidate(sleeve_source="SOC2_EXACT_SCORE_2D_LATTICE",box_type="SPORTS_CORRIDOR",asset="SOCCER",dedupe_key=bj,leg_a=az,leg_b=aA,bk_a=aY,bk_b=aZ,close_ts=float(aa["close_ts"]),now_ts=now,k_low=float(az.get("strike")or 1e2),k_high=float(aA.get("strike")or 101.))
       await a.open_shadow_two_leg_box("SOC2_EXACT_SCORE_2D_LATTICE",bj,"SOCCER",f"{lat.title}: {aa['label']}",az,aA,aY,aZ,float(aa["close_ts"]),.99,{"is_two_leg_box":True,"mode":aa["mode"]})
     elif int(aa["n_legs"])==3 and all(x["token_id"]in u for x in at):
      bv=f"SOC2_3L_{lat.exact_event_id}_{'_'.join(str(x['token_id'])[-6:]for x in at)}";bd=walk_equal_shares_multi_leg_box([{"asks":u[x["token_id"]].get("asks")or[],"fee_rate":float(x["fee_rate"]),"fee_exponent":float(x.get("fee_exponent",1.))}for x in at],BANKROLL_TICKETS["T1000"]["SOC2_EXACT_SCORE_2D_LATTICE"],1.,.988,min_shares=6,min_box_notional_usd=5.5)
      if bd.get("filled"):opps_out.append({"sleeve":"SOC2_EXACT_SCORE_2D_LATTICE","market":f"{lat.title} 3L: {aa['label']}","ask_vwap":bd["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(bd["box_cost_net"]),4),"l1_usd":bd["l1_usd"],"close_ts":aa["close_ts"]});await a.open_shadow_multi_leg_bundle("SOC2_EXACT_SCORE_2D_LATTICE",bv,"SOCCER",f"{lat.title} 3L: {aa['label']}",at,u,float(aa["close_ts"]),1.,.988,{"is_multi_leg_bundle":True,"guaranteed_payout":1.,"mode":aa["mode"]})
    if lat.convert_spec is not None and aX["convert_arbs"]:await a.execute_nr2_subset_convert_arb(lat.convert_spec,aX["convert_arbs"][0],u,opps_out)
  D=[sl for sl in a.nfl_prop_slates.values()if sl.settle_est_ts>now+120.][:8]
  if D:
   ad=sorted({tk for sl in D for rg in(list(sl.anytime_td_by_player.values())+list(sl.two_plus_td_by_player.values())+[r for r_list in sl.ladders_by_player_stat.values()for r in r_list])for tk in(rg.yes_over_token,rg.no_under_token)if tk});P=await a.fetch_books_batch(ad,timeout=3.5)if ad else{};aO={t:p for t,bk in P.items()for p,s in[a._best_ask_sz(bk)]if p<1. and p*s>=8.};aH=a.live_multisport_boards["NFL"][1]if"NFL"in a.live_multisport_boards else[]
   for sl in D:
    for aP in detect_nfl_prp1_boxes(sl,aO,max_box_cost_net=.99):
     X,Z=aP["leg_a"],aP["leg_b"];aC,aE=P.get(X["token_id"]),P.get(Z["token_id"])
     if not aC or not aE:continue
     bi=f"NFL_PRP1_2L_{sl.event_id}_{X['token_id'][-8:]}_{Z['token_id'][-8:]}";a6=walk_equal_shares_dominance_box(aC.get("asks")or[],aE.get("asks")or[],BANKROLL_TICKETS["T1000"]["NFL_PRP1_MILESTONE_AND_MAX_LOCKS"],float(X["fee_rate"]),float(Z["fee_rate"]),fee_exponent_a=float(X["fee_exponent"]),fee_exponent_b=float(Z["fee_exponent"]),max_box_cost_net=.99,min_shares=6,min_box_notional_usd=5.5)
     if a6.get("filled"):
      opps_out.append({"sleeve":"NFL_PRP1_MILESTONE_AND_MAX_LOCKS","market":f"{sl.title} [{aP['label']}]","ask_vwap":a6["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a6["box_cost_net"]),4),"l1_usd":a6["l1_usd"],"close_ts":aP["close_ts"]});q=float(Z1(sl,"kickoff_ts",Z1(sl,"start_ts",.0))or.0);J=bool(q>.0 and now>=(q-60.))
      if(not J and a._can_emit_zero_loss_math_live("NFL_PRP1_MILESTONE_AND_MAX_LOCKS",float(aP["close_ts"]),now)and X.get("market_id")!=Z.get("market_id")and float(a6["box_cost_net"])<=.988 and.0<(float(aP["close_ts"])-now)<=172800.):a.emit_live_two_leg_box_candidate(sleeve_source="NFL_PRP1_MILESTONE_AND_MAX_LOCKS",box_type="SPORTS_CORRIDOR",asset="NFL",dedupe_key=bi,leg_a=X,leg_b=Z,bk_a=aC,bk_b=aE,close_ts=float(aP["close_ts"]),now_ts=now,k_low=float(X.get("strike")or.5),k_high=float(Z.get("strike")or 1.5),extra_fields={"game_start_ts":q,"in_play_sports":J})
      await a.open_shadow_two_leg_box("NFL_PRP1_MILESTONE_AND_MAX_LOCKS",bi,"NFL",f"{sl.title} [{aP['label']}]",X,Z,aC,aE,float(aP["close_ts"]),.99,{"is_two_leg_box":True,"mode":aP["mode"]})
    if aH:
     z=next((g for g in aH if(g.start_ts<=0 or abs(g.start_ts-sl.kickoff_ts)<=10.*3600.)and((_teams_match_fuzzy(sl.away_team,g.away_name)and _teams_match_fuzzy(sl.home_team,g.home_name))!=(_teams_match_fuzzy(sl.away_team,g.home_name)and _teams_match_fuzzy(sl.home_team,g.away_name)))),None)
     if z is not None and z.state in("in","post"):
      bm=a.nfl_summary_cache.get(z.game_id)
      if bm is not None and(now-bm[0])<15.:V=bm[1]
      else:
       try:V=await asyncio.to_thread(fetch_espn_nfl_summary_sync,z.game_id);a.nfl_summary_cache[z.game_id]=(now,V)
       except Z5:V={}
      if V:
       for bz in evaluate_nfl_prp1_live_locks(sl,V,a.score_confirm_tracker,now):bq=f"NFL_PRP1_LK_{sl.event_id}_{bz['market_id']}";y.append({**bz,"sleeve":"NFL_PRP1_MILESTONE_AND_MAX_LOCKS","asset":"NFL","dedupe_key":bq,"max_eff_px":.988,"title":Z1(sl,"title",""),"rules_text":Z1(sl,"rules_text","")})
  if a.barrier_rungs or a.binance_close_rungs:
   aG=[hr for hr in a.barrier_rungs.values()if hr.resolved_yes is None and hr.end_ts>now+120. and hr.asset!="HYPE"and(a.spots.get(hr.asset,.0)<=.0 or abs(math.log(max(1e-9,hr.strike)/a.spots[hr.asset]))<=.35)];ak=[cr for cr in a.binance_close_rungs if cr.close_ts>now+120. and cr.asset!="HYPE"and(a.spots.get(cr.asset,.0)<=.0 or abs(math.log(max(1e-9,cr.strike)/a.spots[cr.asset]))<=.35)];aT=sorted({t for hr in aG for t in(hr.yes_token,hr.no_token)}|{cr.no_token for cr in ak})
   if aT:
    aL=await a.fetch_books_batch(aT,timeout=3.5);be={t:p for t,bk in aL.items()for p,s in[a._best_ask_sz(bk)]if p<1. and s>=8. and p*s>=1.05}
    for ap in detect_cry_inc1_binance_inclusion_boxes(aG,ak,be,now,max_box_cost_net=.992):
     W,Y=ap["leg_a"],ap["leg_b"];aB,aD=aL.get(W["token_id"]),aL.get(Y["token_id"])
     if not aB or not aD:continue
     bh=f"CRY_INC1_{ap['asset']}_{W['market_id']}_{Y['market_id']}";a5=walk_equal_shares_dominance_box(aB.get("asks")or[],aD.get("asks")or[],BANKROLL_TICKETS["T1000"]["CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION"],float(W["fee_rate"]),float(Y["fee_rate"]),fee_exponent_a=float(W["fee_exponent"]),fee_exponent_b=float(Y["fee_exponent"]),max_box_cost_net=.992,min_shares=6,min_box_notional_usd=5.5)
     if a5.get("filled"):
      opps_out.append({"sleeve":"CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION","market":ap["label"],"ask_vwap":a5["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a5["box_cost_net"]),4),"l1_usd":a5["l1_usd"],"close_ts":ap["close_ts"]})
      if(a._can_emit_zero_loss_math_live("CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",float(ap["close_ts"]),now)and float(a5["box_cost_net"])<=.988 and.0<(float(ap["close_ts"])-now)<=604800.):a.emit_live_two_leg_box_candidate(sleeve_source="CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",box_type="BARRIER_MONO",asset=str(ap["asset"]),dedupe_key=bh,leg_a=W,leg_b=Y,bk_a=aB,bk_b=aD,close_ts=float(ap["close_ts"]),now_ts=now,k_low=min(float(W["strike"]),float(Y["strike"])),k_high=max(float(W["strike"]),float(Y["strike"])))
      await a.open_shadow_two_leg_box("CRY_INC1_SAME_ORACLE_BINANCE_INCLUSION",bh,str(ap["asset"]),ap["label"],W,Y,aB,aD,float(ap["close_ts"]),.992,{"is_two_leg_box":True,"mode":ap["mode"],"direction":ap["direction"]})
  F=not(a.single_scan or("fetch_json"in a.__dict__));o=[c for c in y if c["dedupe_key"]not in a.inflight_keys and(F or c["dedupe_key"]not in a.entered_keys)]
  if o:
   ag=await a.fetch_books_batch(sorted({t for c in o for t in(str(c["token_id"]),str(c["opp_token_id"]))if t}),timeout=3.)
   def I(clk_item):x=ag.get(str(clk_item["token_id"]))or{};bk,bB=a._best_ask_sz(x);s=float(clk_item.get("fee_rate")or.0);m=max(60.,float(clk_item.get("close_ts")or(now+3600.))-now);b=.998 if(s<=1e-9 and m<=7200.)else.996;g=sum(float(lv.get("price")or.0)*float(lv.get("size")or.0)for lv in(x.get("asks")or[])if Z0(lv,Mapping)and.0<float(lv.get("price")or.0)<=(b+.002)and float(lv.get("size")or.0)>.0);k=max(.0,float(clk_item.get("volume24hr")or clk_item.get("volume_24hr")or.0));r=int(.7<=bk<=b and(bk*bB)>=5.);c=int(g>=5. or k>=250.);p=int(m<=7200.);t=((max(.0,1.-min(bk,.999))/max(.25,m/3600.))*(1.+.25*math.log1p(g)+.15*math.log1p(k/1e2)));return(r,c,p,round(t,6))
   o.sort(key=I,reverse=True);L={"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER","SP2_NBA_ENDGAME_LOCK","CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH","AFF1_FROZEN_SUBPERIOD_COLLAPSE","XTRACK1_6HANDLE_DEAD_NO","XTRACK1_HORSE_RACING_CLINCH"}
   for a3,d in enumerate(o):
    if(a3&15)==15:await asyncio.sleep(0)
    ae=classify_market_rule_dispute_risk(d)
    if"FINAL"not in str(d.get("mode")or"").upper()and ae["veto_pre_final_clinch"]:continue
    av,au=str(d["token_id"]),str(d["opp_token_id"]);n,al=ag.get(av),ag.get(au)
    if not n or not al:continue
    B=bool(not ae["dispute_risk"]and(float(d["p_lock"])>=.999 or any(k in str(d.get("mode")or"").upper()for k in("FINAL","POST","SETTLED"))));n={**n,"_s2_meta":{"mode":str(d.get("mode")or""),"dispute_risk":bool(ae["dispute_risk"]),"deterministic_clinch_verified":B,"enable_partial_fak_single_leg_sweep":True,"question":str(d.get("question")or d.get("display_label")or"")[:120],**({"volume24hr":round(float(d.get("volume24hr")or.0),2),"volume_24hr":round(float(d.get("volume24hr")or.0),2)}if d.get("volume24hr")is not None else{})}};ax,_=extract_best_bid(al.get("bids")or[])
    if ax>.035:continue
    E=str(d["sleeve"]);aM=float(d.get("fee_rate")or.0);a_=float(d.get("fee_exponent")or 1.);K=float(d.get("max_eff_px")or.988);i=float(d["p_lock"]);f=max(now+6e2,float(d["close_ts"]));e=F;aq=d["dedupe_key"]not in a.entered_keys and d["dedupe_key"]not in a.inflight_keys;bn=(walk_l2_book_asks_depth_capped(n.get("asks")or[],BANKROLL_TICKETS["T1000"][E],BANKROLL_TICKETS["T100"][E],fee_rate=aM,min_l1_usd=15.,max_ask_px=K+1e-4,fee_exponent=a_)if aq else{"filled":False});M=False;af=False
    if bn.get("filled"):
     aW=float(bn["eff_px"]);bb=round(i-aW,4)
     if.72<=aW<=K and bb>=.012:af=True;opps_out.append({"sleeve":E,"market":f"[{d['mode']}] {d['display_label']}","ask_vwap":aW,"p_model":i,"net_edge":bb,"l1_usd":bn["l1_usd"],"close_ts":f})
    T=False;G=E if E in L else"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER";C=(1. if(B and(i>=.9995 or"FINAL"in str(d.get("mode")or"").upper()))else i)
    if(af or(e and B and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_partial_fak_single_leg_sweep",True))))and a._can_emit_zero_loss_math_live(G,f,now,p_model=C,parent=(E if G=="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"and E!=G else"")):ai=(a.compute_live_8e_clinch_max_eff_px(K,C,f-now,zero_fee=(aM<=1e-9))if e else K);T=bool(a.emit_live_single_leg_lock_candidate(sleeve_source=G,asset=str(d["asset"]).upper(),dedupe_key=str(d["dedupe_key"]),token_id=av,opp_token_id=au,market_id=str(d["market_id"]),condition_id=str(d["condition_id"]),side_label=str(d["side_label"]),display_label=str(d["display_label"]),bk_win=n,bk_opp=al,fee_rate=aM,fee_exponent=a_,neg_risk=bool(d.get("neg_risk",False)),close_ts=f,now_ts=now,max_lock_eff_px=ai,max_opp_bid=.025,hold_to_maturity=True,p_model=C,event_id=str(d.get("event_id")or d.get("event_slug")or"")))
    if af:M=await a.open_shadow_position(E,str(d["dedupe_key"]),str(d["asset"]),str(d["display_label"]),str(d["side_label"]),av,aM,i,f,{"market_id":d["market_id"],"condition_id":d["condition_id"],"opp_token_id":au,"mode":d["mode"],"fee_exponent":a_},prefetched_book=n)
    if not M and not T:
     ao=f"MKR_LK1_{d['market_id']}";w=ao not in a.entered_keys and ao not in a.inflight_keys
     if w or(e and ao not in a.inflight_keys):
      ar,aw=extract_best_bid(n.get("bids")or[]);aS,_=a._best_ask_sz(n);aU=a.resolve_2026_maker_rebate_share(str(d["asset"]),E);N=.997 if(e and i>=.999 and(f-now)<=7200.)else.991;aj=.0025 if N>=.997 else.006;H=evaluate_mkr_lock1_post_clinch_rebate_bid(token_id=av,opp_token_id=au,market_id=str(d["market_id"]),condition_id=str(d["condition_id"]),display_label=str(d["display_label"]),source_sleeve=E,p_lock=i,close_ts=f,now_ts=now,best_bid=ar if ar>.0 else None,best_ask=aS if aS<1. else None,opp_best_bid=ax,fee_rate=aM,fee_exponent=a_,maker_rebate_share=aU,neg_risk=bool(d.get("neg_risk",False)),max_maker_bid=N,min_net_edge_ps=aj)
      if H is not None:
       if w:opps_out.append({"sleeve":"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER","market":H["display_label"],"ask_vwap":H["effective_net_cost_per_share"],"p_model":i,"net_edge":round(float(H["expected_net_edge_per_share"]),4),"l1_usd":max(25.,aw),"close_ts":f})
       if(ar>=.94-1e-9 and aw>=10.-1e-6 and a._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",f,now,p_model=i,parent=E)):a.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",asset=str(d["asset"]).upper(),dedupe_key=ao,pair_dedupe_key=str(d["dedupe_key"]),token_id=av,opp_token_id=au,market_id=str(d["market_id"]),condition_id=str(d["condition_id"]),side_label=str(d["side_label"]),display_label=str(d["display_label"]),bk_win=n,bk_opp=al,neg_risk=bool(d.get("neg_risk",False)),close_ts=f,now_ts=now,min_resting_bid=.94,max_resting_bid=N,min_maker_edge=aj,max_opp_bid=.03,hold_to_maturity=True,p_model=i,target_bid_px=float(H["post_only_bid"]),maker_rebate_ps=float(H["maker_rebate_per_share"]),event_id=str(d.get("event_id")or d.get("event_slug")or""))
       if w:await a.post_shadow_maker_entry(sleeve="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",dedupe_key=ao,asset=str(d["asset"]),title=str(H["display_label"]),side_label=str(d["side_label"]),token_id=av,p_model=i,close_ts=f,extra={"market_id":d["market_id"],"condition_id":d["condition_id"],"opp_token_id":au,"source_sleeve":E,"resting_bid_override":H["post_only_bid"],"maker_rebate_ps":H["maker_rebate_per_share"]},prefetched_book=n,ttl_override_sec=180.)
 async def _scan_phase2_macro_counting_gas(a,opps_out,now):
  try:await a._scan_phase2_macro_counting_gas_core(opps_out,now)
  except Z5 as b:logger.warning(f"[ALPHA-124] Phase-2 macro/counting/gas scan notice: {b}")
  if a.single_scan or"fetch_json"in a.__dict__ or not bool(a.__dict__.get("_uma_bg_loop_active")):await a.scan_uma_resolution_bonds(opps_out,now_ts=now)
 async def _scan_phase2_macro_counting_gas_core(a,opps_out,now):
  A=[s for s in a.counting_slates.values()if s.window_end_ts>now+60]
  if A:
   a5=sorted({s.handle for s in A});bv=await asyncio.gather(*(asyncio.to_thread(fetch_xtracker_user_stats_sync,h)for h in a5));K=dict(zip(a5,bv));bg=[t for s in A for b in s.brackets for t in(b.yes_token,b.no_token)];g=await a.fetch_books_batch(bg,timeout=3.5);Y={}
   for bF,bB in g.items():
    br,bC=a._best_ask_sz(bB)
    if br<1. and br*bC>=8.:Y[bF]=br
   for d in A:
    w,F=evaluate_counting_dead_no_locks(d,K.get(d.handle)or{});a._record_market_telemetry(key=f"TW1_SNAP_{d.event_id}",min_interval_sec=120.,now_ts=now,sig=(w,len(F)),payload={"type":"COUNTING_TRACKER_SNAP","slug":d.slug,"handle":d.handle,"verified_floor":w,"dead_open_brackets":len(F),"tte_sec":round(d.window_end_ts-now,0)});v=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{})
    if F and bool(v.get("enable_xtrack1_expanded_handles",True)):
     k=detect_counting_pruned_exhaustive_yes_slate(d,K.get(d.handle)or{},g,max_bundle_cost_net=.99,max_surviving_legs=12,min_shares=5.)
     if k is not None:
      q=k["legs"];opps_out.append({"sleeve":"TW1_COUNTING_TRUNCATION_AND_BOX","market":f"{d.handle} Pruned Exhaustive YES ({len(q)} legs, floor>={w})","ask_vwap":k["bundle_cost_net_ps"],"p_model":1.,"net_edge":k["net_edge_per_share"],"l1_usd":round(float(k["shares"])*float(k["bundle_cost_net_ps"]),2),"close_ts":d.window_end_ts})
      if len(q)==2:a.emit_live_two_leg_box_candidate(sleeve_source="TW1_COUNTING_TRUNCATION_AND_BOX",box_type="COUNTING_DOMINANCE",asset=d.handle.upper(),dedupe_key=f"NR0_PRUNED2_{d.event_id}",leg_a=q[0],leg_b=q[1],bk_a=g.get(q[0]["token_id"])or{},bk_b=g.get(q[1]["token_id"])or{},close_ts=float(d.window_end_ts),now_ts=now);await a.open_shadow_two_leg_box("TW1_COUNTING_TRUNCATION_AND_BOX",f"NR0_PRUNED2_{d.event_id}",d.handle.upper(),f"{d.handle} Pruned 2-Leg YES (floor>={w})",q[0],q[1],g.get(q[0]["token_id"])or{},g.get(q[1]["token_id"])or{},float(d.window_end_ts),.99,{"is_two_leg_box":True,"verified_floor":w,"pruned_exhaustive":True})
      elif 3<=len(q)<=12:a.emit_live_special_v2_box_candidate(box_type="MULTI_LEG_BUNDLE",sleeve_source="TW1_COUNTING_TRUNCATION_AND_BOX",asset=d.handle.upper(),dedupe_key=f"NR0_PRUNED_{d.event_id}",close_ts=float(d.window_end_ts),now_ts=now,payload={"legs":q,"shares":k["shares"],"max_fillable_shares":k["shares"],"cost_per_share":k["bundle_cost_net_ps"],"box_cost_net":k["bundle_cost_net_ps"],"max_box_cost_net":.99,"net_edge_per_share":k["net_edge_per_share"],"neg_risk":True,"includes_unbounded_top_cap":True});await a.open_shadow_multi_leg_bundle("TW1_COUNTING_TRUNCATION_AND_BOX",f"NR0_PRUNED_{d.event_id}",d.handle.upper(),f"{d.handle} Pruned {len(q)}-Leg YES (floor>={w})",q,g,float(d.window_end_ts),1.,.99,{"neg_risk":True,"verified_floor":w,"pruned_exhaustive":True})
    l=a.negrisk_convert_slates.get(d.event_id)
    if(F and l is not None and l.is_closed_convert_safe and bool(v.get("enable_nr_m1_dead_seed_fanout",True))):
     aS={dbr.market_id for dbr in F};ac={int(b_nr.get("question_index")if Z0(b_nr,dict)else b_nr.question_index)for b_nr in l.brackets if(b_nr.get("market_id")if Z0(b_nr,dict)else Z1(b_nr,"market_id",None))in aS and(b_nr.get("question_index")if Z0(b_nr,dict)else Z1(b_nr,"question_index",None))is not None}
     if ac:
      a.__dict__.setdefault("_ws_dead_q_by_event",{})[d.event_id]=set(ac);o=detect_nr_m1_dead_seed_fanout(l,ac,g,fee_bips=int(Z1(l,"fee_bips",0)or 0),min_shares=5.,min_net_edge_usd=.0035)
      if o is not None:opps_out.append({"sleeve":"TW1_COUNTING_TRUNCATION_AND_BOX","market":f"{d.handle} NR_M1 Dead-NO Fanout (Q{o['dead_question_index']})","ask_vwap":o["ask_eff_per_share"],"p_model":1.,"net_edge":o["net_edge_per_share"],"l1_usd":round(float(o["shares"])*float(o["ask_eff_per_share"]),2),"close_ts":d.window_end_ts});a.emit_live_negrisk_convert_candidate(sleeve_source="NR_M1_DEAD_SEED_OVERROUND",spec=l,dedupe_key=f"NRM1_CNT_{d.event_id}_Q{o['dead_question_index']}",arb_hit=o,books_by_token=g,now_ts=now,fee_bips=int(Z1(l,"fee_bips",0)or 0));from src.polymarket_research.riskless_protocol_v2_expansion import record_shadow_instant_negrisk_convert as W;W(a,sleeve="TW1_COUNTING_TRUNCATION_AND_BOX",dedupe_key=f"NRM1_CNT_{d.event_id}_Q{o['dead_question_index']}",asset=d.handle.upper(),title=f"{d.handle} NR_M1 Dead-NO Fanout (Q{o['dead_question_index']})",token_id=str((o.get("no_legs")or[{}])[0].get("token_id")or""),shares=float(o.get("shares")or 5.),cost_per_share=float(o["ask_eff_per_share"]),net_edge_per_share=float(o["net_edge_per_share"]),close_ts=float(d.window_end_ts),now_ts=now,extra={"mode":"NR_M1_DEAD_SEED_OVERROUND","dead_question_index":o["dead_question_index"]})
    for dbr in(F if bool(v.get("enable_xtrack1_6handle_dead_no",True))else()):
     D=g.get(dbr.no_token)
     if not D:continue
     aC,_=extract_best_bid(D.get("bids")or[]);bs,_=a._best_ask_sz(D);I=float(Z1(dbr,"fee_rate",.0)or.0);aq=float(Z1(dbr,"fee_exponent",1.)or 1.);ao=walk_l2_book_asks(D.get("asks")or[],BANKROLL_TICKETS["T1000"]["TW1_COUNTING_TRUNCATION_AND_BOX"],fee_rate=I,min_l1_usd=15.,max_ask_px=.99,fee_exponent=aq);z=bool(ao.get("filled")and.8<=float(ao["eff_px"])<=.99 and round(1.-float(ao["eff_px"]),4)>=.01)
     if z:bt=round(1.-float(ao["eff_px"]),4);opps_out.append({"sleeve":"TW1_COUNTING_TRUNCATION_AND_BOX","market":f"{d.handle} Dead Bracket NO[{dbr.label}] (count>={w})","ask_vwap":ao["eff_px"],"p_model":1.,"net_edge":bt,"l1_usd":ao["l1_usd"],"close_ts":d.window_end_ts})
     J=not(a.single_scan or("fetch_json"in a.__dict__));ax=float(d.window_end_ts-now)
     if 25.<ax<=172800. and(z or(J and bool(v.get("enable_partial_fak_single_leg_sweep",True)))):aR=((.995 if ax<=14400. else(.992 if ax<=43200. else.99))if J else.99);a.emit_live_single_leg_lock_candidate(sleeve_source="TW1_COUNTING_TRUNCATION_AND_BOX",asset=d.handle.upper(),dedupe_key=f"TW1_NO_{dbr.market_id}",token_id=dbr.no_token,opp_token_id=dbr.yes_token,market_id=dbr.market_id,condition_id=dbr.condition_id,side_label="NO",display_label=f"{d.handle} Dead NO[{dbr.label}]",bk_win=D,bk_opp=g.get(dbr.yes_token),fee_rate=I,fee_exponent=aq,neg_risk=bool(dbr.neg_risk),close_ts=float(d.window_end_ts),now_ts=now,max_lock_eff_px=aR,max_opp_bid=.02,hold_to_maturity=(not z or float(ao["eff_px"])>=.98),p_model=1.)
     if z:await a.open_shadow_position("TW1_COUNTING_TRUNCATION_AND_BOX",f"TW1_NO_{dbr.market_id}",d.handle.upper(),f"{d.title} [Dead NO {dbr.label}]","NO",dbr.no_token,I,1.,d.window_end_ts,{"market_id":dbr.market_id,"condition_id":dbr.condition_id,"verified_floor":w,"fee_exponent":aq},prefetched_book=D)
     U=False;Q=Z1(a,"_live_token_balances",None);P=(float(Q.get(dbr.no_token,.0)or.0)if Z0(Q,dict)else None);aE=Z0(Q,dict)and bool(Z1(a,"enable_live_signal_emit",False));L=evaluate_locked_market_reward_carry(1.,aC,bs,dbr.rewards_min_size,dbr.rewards_max_spread,I,held_inventory_shares=P,daily_reward_pool_usd=Z1(dbr,"rewards_daily_rate",None),strict_live_params=aE)
     if L.get("eligible"):
      opps_out.append({"sleeve":"MKR_REWARD_LOCKED_CARRY","market":f"{d.handle} Locked Carry NO[{dbr.label}] @ ${L['resting_bid']:.3f}","ask_vwap":L["resting_bid"],"p_model":1.,"net_edge":L["carry_edge"],"l1_usd":50.,"close_ts":d.window_end_ts});await a.post_shadow_maker_entry("MKR_REWARD_LOCKED_CARRY",f"MKR_RW_{dbr.market_id}",d.handle.upper(),f"{d.title} [Reward Carry NO {dbr.label}]","NO",dbr.no_token,1.,d.window_end_ts,{"market_id":dbr.market_id,"condition_id":dbr.condition_id,"opp_token_id":dbr.yes_token,"resting_bid_override":L["resting_bid"],"inventory_ask":L.get("inventory_ask"),"two_sided_required":bool(L.get("two_sided_required",False))},prefetched_book=D)
      if(is_reward_locked_carry_live_ready(a,1.,min_reward_shares=float(dbr.rewards_min_size or.0),resting_bid_px=float(L["resting_bid"]))and not(bool(L.get("two_sided_required"))and(P is None or P<float(dbr.rewards_min_size or.0)))and Z1(dbr,"neg_risk",None)is not None):aY=float(L["resting_bid"]);a4=a.resolve_2026_maker_rebate_share(d.handle.upper(),"TW1_COUNTING_TRUNCATION_AND_BOX");bl=round(a4*I*((aY*(1.-aY))**aq),5)if I>.0 else.0;U=bool(a.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_REWARD_LOCKED_CARRY",asset=d.handle.upper(),dedupe_key=f"MKR_RW_{dbr.market_id}",pair_dedupe_key=f"MKR_RW_PAIR_{dbr.market_id}",token_id=dbr.no_token,opp_token_id=dbr.yes_token,market_id=dbr.market_id,condition_id=dbr.condition_id,side_label="NO",display_label=f"{d.handle} Reward Carry NO[{dbr.label}]",bk_win=D,bk_opp=g.get(dbr.yes_token),neg_risk=bool(dbr.neg_risk),close_ts=float(d.window_end_ts),now_ts=now,min_resting_bid=.94,max_resting_bid=.994,min_maker_edge=.006,max_opp_bid=.03,hold_to_maturity=True,p_model=1.,target_bid_px=aY,maker_rebate_ps=bl))
     if(not U and not z and J and Z1(dbr,"neg_risk",None)is not None and g.get(dbr.yes_token)is not None and 120.<(float(d.window_end_ts)-now)<=14400. and.94<=aC<=.994 and a._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",float(d.window_end_ts),now,p_model=1.,parent="TW1_COUNTING_TRUNCATION_AND_BOX")):aP=a.resolve_2026_maker_rebate_share(d.handle.upper(),"TW1_COUNTING_TRUNCATION_AND_BOX");bb=round(aP*I*((aC*(1.-aC))**aq),5)if I>.0 else.0;a.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",asset=d.handle.upper(),dedupe_key=f"MKR_TW1_{dbr.market_id}",pair_dedupe_key=f"TW1_NO_{dbr.market_id}",token_id=dbr.no_token,opp_token_id=dbr.yes_token,market_id=dbr.market_id,condition_id=dbr.condition_id,side_label="NO",display_label=f"{d.handle} Dead NO[{dbr.label}] FINAL",bk_win={**D,"_s2_meta":{"is_final":True,"clinch_mode":"FINAL","deterministic_clinch_verified":True}},bk_opp=g.get(dbr.yes_token),neg_risk=bool(dbr.neg_risk),close_ts=float(d.window_end_ts),now_ts=now,min_resting_bid=.94,max_resting_bid=.994,min_maker_edge=.005,max_opp_bid=.02,hold_to_maturity=True,p_model=1.,maker_rebate_ps=bb,event_id=str(d.event_id or d.slug or""))
   az=detect_counting_subwindow_boxes(A,Y,K,max_box_cost_net=1.05)
   if az:bj=az[0];a._record_market_telemetry(f"TW1_BOX_{bj['handle']}",90.,{"type":"COUNTING_SUBWINDOW_BEST","handle":bj["handle"],"net_box_l1":bj["box_cost_net"],"label":bj["label"]},now_ts=now,sig=(bj["label"],bj["box_cost_net"]))
   for tb in az:
    at,au=tb["leg_a"],tb["leg_b"];al,am=g.get(at["token_id"]),g.get(au["token_id"])
    if not al or not am:continue
    aL=f"TW1_BOX_{at['market_id']}_{au['market_id']}"
    if float(tb["box_cost_net"])<=.993:
     a7=walk_equal_shares_dominance_box(al.get("asks")or[],am.get("asks")or[],BANKROLL_TICKETS["T1000"]["TW1_COUNTING_TRUNCATION_AND_BOX"],float(at.get("fee_rate",.0)),float(au.get("fee_rate",.0)),fee_exponent_a=float(at.get("fee_exponent",1.)),fee_exponent_b=float(au.get("fee_exponent",1.)),max_box_cost_net=.993,min_shares=6,min_box_notional_usd=5.5)
     if a7.get("filled"):
      opps_out.append({"sleeve":"TW1_COUNTING_TRUNCATION_AND_BOX","market":f"Counting Box {tb['label']}","ask_vwap":a7["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a7["box_cost_net"]),4),"l1_usd":a7["l1_usd"],"close_ts":tb["close_ts"]});N=False
      if(float(tb["close_ts"])-now)<=86400. and float(a7["box_cost_net"])<=.99:N=a.emit_live_two_leg_box_candidate(sleeve_source="TW1_COUNTING_TRUNCATION_AND_BOX",box_type="COUNTING_DOMINANCE",asset=tb["handle"].upper(),dedupe_key=aL,leg_a=at,leg_b=au,bk_a=al,bk_b=am,close_ts=float(tb["close_ts"]),now_ts=now)
      await a.open_shadow_two_leg_box("TW1_COUNTING_TRUNCATION_AND_BOX",aL,tb["handle"].upper(),f"Counting Box {tb['label']}",at,au,al,am,float(tb["close_ts"]),.993,{"is_two_leg_box":True,"banked":tb["banked"]})
      if not N:a.post_zero_fee_maker_anchor_box("TW1",tb["handle"].upper(),f"ZFA_{aL}",at,au,al,am,float(tb["close_ts"]),f"Counting Box {tb['label']}",now,prefetched_books=g,live_emit_only=True)
     else:a.post_zero_fee_maker_anchor_box("TW1",tb["handle"].upper(),f"ZFA_{aL}",at,au,al,am,float(tb["close_ts"]),f"Counting Box {tb['label']}",now,prefetched_books=g)
    elif float(tb["box_cost_net"])<=1.035:a.post_zero_fee_maker_anchor_box("TW1",tb["handle"].upper(),f"ZFA_{aL}",at,au,al,am,float(tb["close_ts"]),f"Counting Box {tb['label']}",now,prefetched_books=g)
  a6=[lg for lg in(a.fomc_truth_legs+a.oil_senate_truth_legs)if float(lg["end_ts"])>now+60]
  if a6:
   E=await a.fetch_books_batch(sorted({str(lg["token_id"])for lg in a6}),timeout=3.5);bm={t:p for t,bk in E.items()for p,s in[a._best_ask_sz(bk)]if p<1. and p*s>=8.}
   for H,f,aW,bh,be in(("FED1_CENTRAL_BANK_LP_BOX","FOMC",a.fomc_truth_legs,ALL_FOMC_MASK,"FOMC_LP_BEST"),("COND1_MACRO_PARTITION_BOX","OIL_SENATE",a.oil_senate_truth_legs,ALL_OIL_SENATE_MASK,"OIL_SENATE_PARTITION_BEST")):
    if not aW:continue
    aK=find_cross_event_bitmask_boxes(aW,bm,bh,max_2leg_cost=1.05,max_3leg_cost=1.03)
    if aK:b0=aK[0];a._record_market_telemetry(f"{be}_DIAG",90.,{"type":be,"n_legs":b0["n_legs"],"net_box_l1":b0["box_cost_net"],"label":b0["label"]},now_ts=now,sig=(b0["label"],b0["box_cost_net"]))
    for bx in aK:
     bc=bx["legs"]
     if int(bx["n_legs"])==2:
      af,ag=bc[0],bc[1];S,T=E.get(af["token_id"]),E.get(ag["token_id"])
      if not S or not T:continue
      aX=f"{f}_2L_{af['token_id'][-8:]}_{ag['token_id'][-8:]}"
      if float(bx["box_cost_net"])<=.994:
       a9=walk_equal_shares_dominance_box(S.get("asks")or[],T.get("asks")or[],BANKROLL_TICKETS["T1000"][H],float(af.get("fee_rate",.0)),float(ag.get("fee_rate",.0)),fee_exponent_a=float(af.get("fee_exponent",1.)),fee_exponent_b=float(ag.get("fee_exponent",1.)),max_box_cost_net=.994,min_shares=6,min_box_notional_usd=5.5);y=False
       if H=="COND1_MACRO_PARTITION_BOX":
        aV=a.is_sleeve_grad8_ready("COND1_MACRO_PARTITION_BOX");aG=float(bx["close_ts"])-now;R=(.992 if aG<=172800. else.988)if aV else.985;aD=604800. if aV else 1.08e5;aF=a9 if(a9.get("filled")and float(a9["box_cost_net"])<=R)else a._walk_2l_live_clip(S,T,af,ag,R,nav_usd=a._resolve_gatling_starting_nav_usd(default_nav_usd=160.))
        if aF.get("filled")and.0<aG<=aD and float(aF["box_cost_net"])<=R:y=a.emit_live_two_leg_box_candidate(sleeve_source=H,box_type="MACRO_DOMINANCE",asset=f,dedupe_key=aX,leg_a=af,leg_b=ag,bk_a=S,bk_b=T,close_ts=float(bx["close_ts"]),now_ts=now,k_low=1e2,k_high=101.,max_box_cost_override=R)
       if a9.get("filled"):
        opps_out.append({"sleeve":H,"market":f"{f} {bx['label']}","ask_vwap":a9["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(a9["box_cost_net"]),4),"l1_usd":a9["l1_usd"],"close_ts":bx["close_ts"]})
        if(H=="FED1_CENTRAL_BANK_LP_BOX"and a._can_emit_zero_loss_math_live("FED1_CENTRAL_BANK_LP_BOX",float(bx["close_ts"]),now)and(float(bx["close_ts"])-now)<=604800. and float(a9["box_cost_net"])<=.99):y=a.emit_live_two_leg_box_candidate(sleeve_source=H,box_type="MACRO_DOMINANCE",asset=f,dedupe_key=aX,leg_a=af,leg_b=ag,bk_a=S,bk_b=T,close_ts=float(bx["close_ts"]),now_ts=now,k_low=1e2,k_high=101.,max_box_cost_override=.99)
        await a.open_shadow_two_leg_box(H,aX,f,f"{f} {bx['label']}",af,ag,S,T,float(bx["close_ts"]),.994,{"is_two_leg_box":True,"double_pay_states":bx["double_pay_states"]})
        if not y:a.post_zero_fee_maker_anchor_box(f,f,f"ZFA_{aX}",af,ag,S,T,float(bx["close_ts"]),f"{f} {bx['label']}",now,prefetched_books=E,live_emit_only=True)
       else:a.post_zero_fee_maker_anchor_box(f,f,f"ZFA_{aX}",af,ag,S,T,float(bx["close_ts"]),f"{f} {bx['label']}",now,prefetched_books=E)
      elif float(bx["box_cost_net"])<=1.035:a.post_zero_fee_maker_anchor_box(f,f,f"ZFA_{aX}",af,ag,S,T,float(bx["close_ts"]),f"{f} {bx['label']}",now,prefetched_books=E)
     elif int(bx["n_legs"])==3 and float(bx["box_cost_net"])<=.992:
      by=f"{f}_3L_{'_'.join(x['token_id'][-6:]for x in bc)}";aT=walk_equal_shares_multi_leg_box([{"asks":E[x["token_id"]].get("asks")or[],"fee_rate":float(x.get("fee_rate",.0)),"fee_exponent":float(x.get("fee_exponent",1.))}for x in bc],BANKROLL_TICKETS["T1000"][H],1.,.992,min_shares=6,min_box_notional_usd=5.5)
      if aT.get("filled"):
       opps_out.append({"sleeve":H,"market":f"{f} 3-Leg {bx['label']}","ask_vwap":aT["box_cost_net"],"p_model":1.,"net_edge":round(1.-float(aT["box_cost_net"]),4),"l1_usd":aT["l1_usd"],"close_ts":bx["close_ts"]})
       if((float(bx["close_ts"])-now)<=172800. and float(aT["box_cost_net"])<=.99 and all(Z0(x.get("neg_risk"),bool)for x in bc)):
        O=[]
        for ak in bc:
         bA=E.get(str(ak["token_id"]))or{};bn,bo=a._best_ask_sz(bA)
         if bn<1. and bo>=5.:O.append({"token_id":str(ak["token_id"]),"opp_token_id":str(ak.get("opp_token_id")or""),"market_id":str(ak.get("market_id")or""),"condition_id":str(ak.get("condition_id")or""),"side":str(ak.get("side")or"YES"),"label":str(ak.get("label")or""),"fee_rate":float(ak.get("fee_rate",.0)),"fee_exponent":float(ak.get("fee_exponent",1.)),"neg_risk":bool(ak["neg_risk"]),"ask_px":bn,"ask_size":bo})
        if len(O)==3:a.emit_live_special_v2_box_candidate(box_type="MULTI_LEG_BUNDLE",sleeve_source=H,asset=f,dedupe_key=by,close_ts=float(bx["close_ts"]),now_ts=now,payload={"legs":O,"shares":aT["shares"],"max_fillable_shares":min(float(aT["shares"]),min(float(c["ask_size"])for c in O)),"cost_per_share":float(aT["box_cost_net"]),"box_cost_net":float(aT["box_cost_net"]),"max_box_cost_net":.99,"net_edge_per_share":round(1.-float(aT["box_cost_net"]),6),"neg_risk":any(bool(c["neg_risk"])for c in O)})
       await a.open_shadow_multi_leg_bundle(H,by,f,f"{f} 3-Leg {bx['label']}",bc,E,float(bx["close_ts"]),1.,.992,{"is_multi_leg_bundle":True,"guaranteed_payout":1.})
  Z=[e for e in(a.gas_events_raw.get("us-gas-price-daily")or[])if not e.get("closed")]
  if Z:
   a2=await asyncio.to_thread(fetch_aaa_national_gas_sync)
   if a2:
    a._record_market_telemetry("AAA_GAS_SNAP",3e2,{"type":"AAA_GAS_SNAP",**a2},now_ts=now,sig=(a2["as_of_date"],a2["current_regular"]));r=float(a2["current_regular"]);aJ=a2.get("yesterday_regular");X=aJ is not None and abs(r-float(aJ))>=5e-4
    for V in Z:
     u=_parse_iso_ts(V.get("endDate"))or.0
     if not(60.<(u-now)<=57600.):continue
     if(u-now)>21600. and not X:continue
     bd=re.search(r"(20\d{2}-\d{2}-\d{2})",str(V.get("slug")or""));bu=bd.group(1)if bd else datetime.fromtimestamp(u,tz=NY_TZ).date().isoformat()
     if bu!=a2["as_of_date"]:continue
     a1=[]
     for mg in(V.get("markets")or[]):
      if mg.get("closed"):continue
      ai,aM=_extract_market_fee_rate(mg);aN=_parse_clob_tokens(mg);bw=parse_gas_daily_bracket(str(mg.get("groupItemTitle")or mg.get("question")or""))
      if aN and bw:a1.append((mg,aN,bw,ai,aM))
     if not a1:continue
     aA=await a.fetch_books_batch([t for _,tk,_,_,_ in a1 for t in tk],timeout=3.)
     for mg,aN,(bi,a8),ai,aM in a1:
      C=str(mg.get("id")or"");an=str(mg.get("groupItemTitle")or"")
      if(bi==.0 or r>=bi+.0015)and(not math.isfinite(a8)or r<=a8-.0015):j,ae="YES",aN[0]
      elif r<=bi-.002 or(math.isfinite(a8)and r>=a8+.002):j,ae="NO",aN[1]
      else:continue
      n=aN[1]if j=="YES"else aN[0];aB=mg.get("negRisk")if mg.get("negRisk")is not None else V.get("negRisk");ar=aA.get(ae)
      if not ar:continue
      wg=walk_l2_book_asks(ar.get("asks")or[],BANKROLL_TICKETS["T1000"]["GAS1_AAA_GASOLINE_LOCK"],fee_rate=ai,min_l1_usd=15.,max_ask_px=.985,fee_exponent=aM);B=bool(wg.get("filled")and.75<=float(wg["eff_px"])<=.983)
      if B:opps_out.append({"sleeve":"GAS1_AAA_GASOLINE_LOCK","market":f"AAA Gas ${r:.4f} ({a2['as_of_date']}) -> {j}[{an}]","ask_vwap":wg["eff_px"],"p_model":.998,"net_edge":round(.998-float(wg["eff_px"]),4),"l1_usd":wg["l1_usd"],"close_ts":u});await a.open_shadow_position("GAS1_AAA_GASOLINE_LOCK",f"GAS1_{C}_{j}","AAA_GAS",f"{V.get('title')} [{j} {an}]",j,ae,ai,.998,u,{"market_id":C,"condition_id":str(mg.get("conditionId")or""),"opp_token_id":n,"neg_risk":bool(aB)if Z0(aB,bool)else False,"aaa_price":r,"as_of_date":a2["as_of_date"],"fee_exponent":aM},prefetched_book=ar)
      ah=not(a.single_scan or("fetch_json"in a.__dict__));ap=(((bi==.0 or r>=bi+.002)and(not math.isfinite(a8)or r<=a8-.002))if j=="YES"else(r<=bi-.002 or(math.isfinite(a8)and r>=a8+.002)));i=.999 if ap else.998
      if(Z0(aB,bool)and 30.<(u-now)<=28800. and(B or(ah and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_partial_fak_single_leg_sweep",True))))and a._can_emit_zero_loss_math_live("GAS1_AAA_GASOLINE_LOCK",u,now,p_model=i)):a.emit_live_single_leg_lock_candidate(sleeve_source="GAS1_AAA_GASOLINE_LOCK",asset="AAA_GAS",dedupe_key=f"GAS1_{C}_{j}",token_id=ae,opp_token_id=n,market_id=C,condition_id=str(mg.get("conditionId")or""),side_label=j,display_label=f"AAA Gas ${r:.4f} {j}[{an}]"[:56],bk_win=ar,bk_opp=aA.get(n),fee_rate=ai,fee_exponent=aM,neg_risk=bool(aB),close_ts=float(u),now_ts=now,max_lock_eff_px=.992 if(u-now)<=14400. else.988,max_opp_bid=.015,hold_to_maturity=True,p_model=i,event_id=str(V.get("id")or V.get("slug")or""))
      a0,_=extract_best_bid(ar.get("bids")or[]);bz,_=a._best_ask_sz(ar);M=False;aH=a.resolve_2026_maker_rebate_share("AAA_GAS","GAS1_AAA_GASOLINE_LOCK");ab=Z1(a,"_live_token_balances",None);aa=(float(ab.get(ae,.0)or.0)if Z0(ab,dict)else None);aQ=Z0(ab,dict)and bool(Z1(a,"enable_live_signal_emit",False));a3=a._extract_gamma_daily_reward_pool(mg);aj=evaluate_locked_market_reward_carry(i,a0,bz,float(mg.get("rewardsMinSize")or.0),float(mg.get("rewardsMaxSpread")or.0),ai,held_inventory_shares=aa,daily_reward_pool_usd=a3,strict_live_params=aQ)
      if aj.get("eligible"):
       opps_out.append({"sleeve":"MKR_REWARD_LOCKED_CARRY","market":f"AAA Gas Locked Carry {j}[{an}] @ ${aj['resting_bid']:.3f}","ask_vwap":aj["resting_bid"],"p_model":i,"net_edge":aj["carry_edge"],"l1_usd":50.,"close_ts":u});await a.post_shadow_maker_entry("MKR_REWARD_LOCKED_CARRY",f"MKR_RW_GAS_{C}_{j}","AAA_GAS",f"{V.get('title')} [Reward Carry {j} {an}]",j,ae,i,u,{"market_id":C,"condition_id":str(mg.get("conditionId")or""),"opp_token_id":n,"resting_bid_override":aj["resting_bid"],"inventory_ask":aj.get("inventory_ask"),"two_sided_required":bool(aj.get("two_sided_required",False))},prefetched_book=ar)
       if(is_reward_locked_carry_live_ready(a,i,min_reward_shares=float(mg.get("rewardsMinSize")or.0),resting_bid_px=float(aj["resting_bid"]))and not(bool(aj.get("two_sided_required"))and(aa is None or aa<float(mg.get("rewardsMinSize")or.0)))and aB is not None and aA.get(n)is not None and a._can_emit_zero_loss_math_live("GAS1_AAA_GASOLINE_LOCK",float(u),now,p_model=i)):aw=float(aj["resting_bid"]);ba=round(aH*ai*((aw*(1.-aw))**aM),5)if ai>.0 else.0;M=bool(a.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_REWARD_LOCKED_CARRY",asset="AAA_GAS",dedupe_key=f"MKR_RW_GAS_{C}_{j}",pair_dedupe_key=f"MKR_RW_GASPAIR_{C}",token_id=ae,opp_token_id=n,market_id=C,condition_id=str(mg.get("conditionId")or""),side_label=j,display_label=f"AAA Gas Reward Carry {j}[{an}]",bk_win=ar,bk_opp=aA.get(n),neg_risk=bool(aB),close_ts=float(u),now_ts=now,min_resting_bid=.94,max_resting_bid=.993 if i>=.999 else.99,min_maker_edge=.006 if i>=.999 else.008,max_opp_bid=.03,hold_to_maturity=True,p_model=i,target_bid_px=aw,maker_rebate_ps=ba,event_id=str(V.get("id")or V.get("slug")or"")))
      if(not M and not B and ah and i>=.999 and Z0(aB,bool)and aA.get(n)is not None and 120.<(float(u)-now)<=14400. and.94<=a0<=.994 and a._can_emit_zero_loss_math_live("MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",float(u),now,p_model=i,parent="GAS1_AAA_GASOLINE_LOCK")):bf=round(aH*ai*((a0*(1.-a0))**aM),5)if ai>.0 else.0;a.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",asset="AAA_GAS",dedupe_key=f"MKR_GAS1_{C}_{j}",pair_dedupe_key=f"GAS1_{C}_{j}",token_id=ae,opp_token_id=n,market_id=C,condition_id=str(mg.get("conditionId")or""),side_label=j,display_label=f"AAA Gas ${r:.4f} {j}[{an}] FINAL"[:56],bk_win=ar,bk_opp=aA.get(n),neg_risk=bool(aB),close_ts=float(u),now_ts=now,min_resting_bid=.94,max_resting_bid=.993,min_maker_edge=.006,max_opp_bid=.015,hold_to_maturity=True,p_model=i,maker_rebate_ps=bf,event_id=str(V.get("id")or V.get("slug")or""))
  ad=a.gas_events_raw.get("all_gas")or[e for lst in a.gas_events_raw.values()for e in(lst or[])]
  if ad:
   aI=sorted({t for ev in ad for m in(ev.get("markets")or[])if not m.get("closed")for t in(_parse_clob_tokens(m)or())})[:120]
   if aI:
    ay=await a.fetch_books_batch(aI,timeout=3.)
    for G in scan_gas_r0_from_gamma_events(ad,ay,nav_usd=float(Z1(a,"bankroll_usd",263.94)),now_ts=now):
     bp,bq=G["leg_a"],G["leg_b"];aZ,a_=ay.get(bp["token_id"]),ay.get(bq["token_id"])
     if not aZ or not a_:continue
     opps_out.append({"sleeve":"GAS_CROSS_HORIZON_AND_LADDER_R0","market":G["title"],"ask_vwap":.96,"p_model":1.,"net_edge":round(G["min_state_net_payoff_usd"],4),"l1_usd":20.,"close_ts":G["close_ts"]});await a.open_shadow_two_leg_box(sleeve="GAS_CROSS_HORIZON_AND_LADDER_R0",dedupe_key=G["dedupe_key"],asset="GAS",title=G["title"],leg_a=bp,leg_b=bq,bk_a=aZ,bk_b=a_,close_ts=float(G["close_ts"]),max_box_cost_net=.992)
     if a._can_emit_zero_loss_math_live("GAS_CROSS_HORIZON_AND_LADDER_R0",float(G["close_ts"]),now,p_model=1.):a.emit_live_two_leg_box_candidate(sleeve_source="GAS_CROSS_HORIZON_AND_LADDER_R0",box_type="LADDER_MONO",asset="GAS",dedupe_key=G["dedupe_key"],leg_a=bp,leg_b=bq,bk_a=aZ,bk_b=a_,close_ts=float(G["close_ts"]),now_ts=now)
 def has_live_nba_window(self,now_ts):return any((sp.tipoff_ts-6e2)<=now_ts<=(sp.tipoff_ts+5.5*3600.)for sp in self.nba_games.values())
 def has_live_sports_window(a,now_ts):return(a.has_live_nba_window(now_ts)or any((c.start_ts-6e2)<=now_ts<=(c.start_ts+5.5*3600.)for c in a.multi_sport_games.values())or any((c.end_ts-2.5*3600.)<=now_ts<=(c.end_ts+1.5*3600.)for c in a.soccer_trees.values())or any((c.end_ts-3.5*3600.)<=now_ts<=(c.end_ts+1.*3600.)for c in a.tennis_specs.values())or any((b.start_ts-6e2)<=now_ts<=(b.start_ts+5.5*3600.)for b in a.aff1_bundles.values())or any((c.end_ts-2.5*3600.)<=now_ts<=(c.end_ts+2.*3600.)for c in a.soc2_lattices.values())or any((c.kickoff_ts-6e2)<=now_ts<=(c.kickoff_ts+5.5*3600.)for c in a.nfl_prop_slates.values()))
 def _load_registry_proposed_uma_markets(g,now_ts):
  b=g.__dict__.get("_universe_registry_db_path")
  if b is not None:f=Path(b)
  elif"fetch_json"in g.__dict__ and not g.__dict__.get("_enable_default_universe_registry_in_mock"):return{}
  else:f=PROJECT_ROOT/"data"/"universe"/"market_registry.sqlite3"
  if not f.is_file():return{}
  m={}
  try:
   l=sqlite3.connect(f"file:{f.as_posix()}?mode=ro",uri=True,timeout=2.)
   try:o=l.execute("SELECT market_id, event_id, condition_id, question_id, neg_risk, neg_risk_request_id, slug, question, outcomes_json, token_ids_json, indicative_prices_json, accepting_orders, enable_order_book, fees_enabled, fee_rate_bps, resolution_source, rule_summary, end_date_iso, volume_24hr, liquidity_usd FROM markets WHERE active=1 AND closed=0 AND archived=0 AND is_kmia_frozen_d001=0 AND lower(uma_resolution_status)='proposed'");k=o.fetchall()
   finally:l.close()
   for r in k:
    i=str(r[0]or"").strip()
    if not i or i in("6707502","6707503"):continue
    e=bool(r[4]);h=f"{r[16]or''}\n{r[15]or''}".strip();c=r[10]or"[]";a=.0
    if Z0(c,str)and c.strip().startswith("["):
     try:
      d=[float(x)for x in json.loads(c)[:2]]
      if d and.0<d[0]<1.:a=d[0]
      elif len(d)>=2 and.0<d[1]<1.:a=1.-d[1]
     except Z5:a=.0
    n={"id":i,"_parent_event_id":str(r[1]or"").strip(),"conditionId":str(r[2]or"").strip(),"questionID":str(r[3]or"").strip(),"negRisk":e,"negRiskRequestID":str(r[5]or"").strip(),"slug":str(r[6]or"").strip(),"question":str(r[7]or""),"description":h,"outcomes":r[8]or"[]","clobTokenIds":r[9]or"[]","outcomePrices":c,"acceptingOrders":bool(r[11]),"enableOrderBook":bool(r[12]),"feesEnabled":bool(r[13]),"takerBaseFee":float(r[14]or.0),"umaResolutionStatus":"proposed","resolvedBy":("0x69c47de9d4d3dad79590d61b9e05918e03775f24"if e else"0x65070be91477460d8a7aeeb94ef92fe056c2f2a7"),"endDate":str(r[17]or""),"volume24hr":float(r[18]or.0),"liquidity":float(r[19]or.0),"closed":False,"archived":False,"_eval_now_ts":float(now_ts)}
    if.0<a<1.:n["bestBid"]=round(a,6);n["bestAsk"]=round(a,6)
    j,_=is_objective_uma_market(n)
    if j:m[i]=n
  except Z5:return{}
  return m
 async def discover_uma_proposed_markets(d,now_ts):
  m=datetime.fromtimestamp(now_ts+12.*3600.,tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ");r=bool(d.single_scan or("fetch_json"in d.__dict__));p=Z1(d,"uma_proposed_markets",None);e=bool(d.single_scan or not p or(now_ts-float(Z1(d,"_last_deep_uma_sweep_ts",.0)or.0))>=3e2)
  if e:H=range(0,900,100);B=range(0,400,100);C=range(0,1500 if r else 1200,100);s=(0,100,200,300);d._last_deep_uma_sweep_ts=now_ts
  else:H=(0,100,200);B=(0,100,200);C=(0,100,200);s=(0,100,200)
  q=[*((f"{GAMMA_URL}/markets?closed=false&active=true&order=volume24hr&ascending=false&limit=100&offset={Q}",5.5)for Q in H),*((f"{GAMMA_URL}/markets?closed=false&active=true&end_date_max={m}&order=volume24hr&ascending=false&limit=100&offset={Q}",5.5)for Q in B),*((f"{GAMMA_URL}/events?active=true&closed=false&order=volume24hr&ascending=false&limit=100&offset={Q}",6.)for Q in C),*((f"{GAMMA_URL}/events?active=true&closed=false&end_date_max={m}&order=endDate&ascending=false&limit=100&offset={Q}",6.)for Q in s)]
  def c(m_in):
   i=m_in.get("_parent_event_id")
   if not i and Z0(m_in.get("events"),list)and m_in["events"]:
    x=m_in["events"][0]
    if Z0(x,dict)and(x.get("id")or x.get("slug")):i=str(x.get("id")or x.get("slug")).strip()
   R=("events","chats","image","icon","twitterCardImage","featuredImage","clobRewards","imageOptimized","iconOptimized","featuredImageOptimized","tags","categories","resolutionSource","seriesEvents");Q={k:(v[:600]if k=="description"and Z0(v,str)and len(v)>600 else v)for k,v in m_in.items()if k not in R}
   if i and"_parent_event_id"not in Q:Q["_parent_event_id"]=i
   return Q
  I=asyncio.create_task(asyncio.to_thread(d._load_registry_proposed_uma_markets,now_ts));g={}if e else dict(p or{});b=set()
  for z in range(0,len(q),4):
   if z>0 and(z//4)%3==0 and not d.single_scan:f=[];d._release_unused_heap_memory()
   t=q[z:z+4];f=await asyncio.gather(*(d.fetch_json(R,timeout=Q)for R,Q in t))
   for P in f:
    if not Z0(P,list):continue
    for j in P:
     if not Z0(j,dict):continue
     d._strip_gamma_bloat_inplace(j);o=j.get("markets")
     if Z0(o,list):
      G=j.get("negRisk");u=str(j.get("id")or j.get("slug")or"").strip();w=str(j.get("slug")or"").strip()
      for K in o:
       if not Z0(K,dict):continue
       n=str(K.get("id")or"").strip()
       if not n or n in b or n in("6707502","6707503"):continue
       b.add(n)
       if(("negRisk"not in K and G is not None)or(u and"_parent_event_id"not in K)or(w and"_ev_slug"not in K)):K={**K,**({"negRisk":G}if("negRisk"not in K and G is not None)else{}),**({"_parent_event_id":u}if(u and"_parent_event_id"not in K)else{}),**({"_ev_slug":w}if(w and"_ev_slug"not in K)else{})}
       N,_=is_objective_uma_market(K)
       if N:g[n]=c(K)
       elif not e:g.pop(n,None)
     else:
      J=str(j.get("id")or"").strip()
      if not J or J in b or J in("6707502","6707503"):continue
      b.add(J);L,_=is_objective_uma_market(j)
      if L:g[J]=c(j)
      elif not e:g.pop(J,None)
   del f
  a=await I
  if a:
   h=sorted([m_id for m_id in a if m_id not in g],key=lambda Q:-((1e6 if(.9<=float(a[Q].get("bestBid")or.0)<=.9985 or.001<=float(a[Q].get("bestAsk")or 1.)<=.1)else.0)+float(a[Q].get("volume24hr")or.0)))
   for m_id in h:g[m_id]=c(a[m_id])if Z0(a[m_id],dict)else a[m_id]
   if h and"fetch_json"not in d.__dict__:
    D=h[:160];A=[D[i:i+40]for i in range(0,len(D),40)];F=await asyncio.gather(*(d.fetch_json(f"{GAMMA_URL}/markets?limit=50&"+"&".join(f"id={x}"for x in ch),timeout=4.5)for ch in A),return_exceptions=True)
    for M in F:
     if not Z0(M,list):continue
     for E in M:
      if not Z0(E,dict):continue
      d._strip_gamma_bloat_inplace(E);y=str(E.get("id")or"").strip()
      if not y or y in("6707502","6707503"):continue
      O,_=is_objective_uma_market(E)
      if O:g[y]=c(E)
      else:g.pop(y,None)
  f=[];from src.polymarket_research.riskless_protocol_v2_expansion import cap_and_slim_uma_proposed_markets as l;l(g,max_items=600);d.uma_proposed_markets=g;d.last_uma_discovery_ts=now_ts
  if not d.single_scan:d._release_unused_heap_memory()
 async def scan_uma_resolution_bonds(c,opps_out,now_ts=None):
  K=float(now_ts if now_ts is not None else time.time())
  if c.single_scan or not c.uma_proposed_markets or(K-c.last_uma_discovery_ts)>=30.:await c.discover_uma_proposed_markets(K)
  from src.polymarket_research.riskless_protocol_v2_expansion import augment_uma_proposed_from_universe_and_polygon as B;await B(c,K,gamma_url=GAMMA_URL)
  if not c.uma_proposed_markets:return
  e=[];o=[];b=not(c.single_scan or("fetch_json"in c.__dict__))
  for mid,m in list(c.uma_proposed_markets.items()):
   aJ=f"BOND1_{mid}"
   if aJ in c.inflight_keys or(not b and aJ in c.entered_keys):continue
   F=c.uma_onchain_cache.get(mid);aI=float(m.get("bestBid")or.0);aC=float(m.get("bestAsk")or 1.);ax=bool(.88<=aI<=.999 or.001<=aC<=.12 or.88<=aC<=.999);aH=90. if ax else 240.
   if F is not None:
    aM=str(F[1].get("reason")or"")
    if any(k in aM for k in("DISPUTER","TIE_50_50","QUESTION_FLAGS","PRIOR_DISPUTE","PREMATURE_PROPOSAL","MARKET_BEFORE_END_DATE")):aH=3e2
   if F is not None and(K-F[0])<aH:
    ver=F[1]
    if ver.get("verified"):
     U=None
     if c.live_nba_board and":"in str(m.get("question")or""):
      for aL in c.live_nba_board:
       az=str(Z1(aL,"game_id","")or"")
       if az and az in c.nba_boxscore_cache:U=c.nba_boxscore_cache[az][1];break
     at,_=(verify_uma_against_nba_live(m,int(ver["win_index"]),c.live_nba_board,player_stats=U)if U else verify_uma_against_nba_live(m,int(ver["win_index"]),c.live_nba_board))
     if at:e.append((mid,m,ver))
   else:ad=(1e6 if(.9<=aI<=.9985 or.001<=aC<=.1 or.9<=aC<=.9985)else.0)+float(m.get("volume24hr")or.0);o.append((ad,mid,m))
  if o:
   o.sort(key=lambda x:-x[0]);aG=asyncio.Semaphore(3)
   async def ac(mid_u,m_u):
    async with aG:a=await asyncio.to_thread(verify_uma_onchain_proposal_sync,m_u,None,K);return mid_u,m_u,a
   aq=await asyncio.gather(*(ac(mid_u,m_u)for _,mid_u,m_u in o[:32]))
   for mid_u,m_u,ver in aq:
    c.uma_onchain_cache[mid_u]=(K,ver)
    if not ver.get("verified"):continue
    N=None
    if c.live_nba_board and":"in str(m_u.get("question")or""):
     for aK in c.live_nba_board:
      ar=str(Z1(aK,"game_id","")or"")
      if ar and ar in c.nba_boxscore_cache:N=c.nba_boxscore_cache[ar][1];break
    at,_=(verify_uma_against_nba_live(m_u,int(ver["win_index"]),c.live_nba_board,player_stats=N)if N else verify_uma_against_nba_live(m_u,int(ver["win_index"]),c.live_nba_board))
    if at:e.append((mid_u,m_u,ver))
  e=[(mid,m,ver)for mid,m,ver in e if passes_uma_bond_dispute_guard(m,{**ver,"allow_pre_book_fast_season":True}if Z0(ver,dict)else ver)]
  if not e:return
  ay=[t for _,_,ver in e for t in(str(ver["win_token"]),str(ver["lose_token"]))];Y=await c.fetch_books_batch(ay,timeout=3.5);am=BANKROLL_TICKETS["T1000"]["BOND1_UMA_RESOLUTION_CARRY"];from src.polymarket_research.riskless_protocol_v2_expansion import extract_gamma_parent_event_id as ab
  def R(entry):
   _,aX,aY=entry;aW=Y.get(str(aY["win_token"]))or{};a0=Y.get(str(aY["lose_token"]))or{};aU,a2=extract_best_bid(aW.get("bids")or[]);aZ,_=extract_best_bid(a0.get("bids")or[]);a_,a3=c._best_ask_sz(aW);a1=float(aY.get("fee_rate")or.0);aT=max(3e2,float(aY.get("rem_challenge_sec")or 3600.));x=.998 if(a1<=1e-9 and aT<=7200.)else.996;aP=sum(float(lv.get("price")or.0)*float(lv.get("size")or.0)for lv in(aW.get("asks")or[])if Z0(lv,Mapping)and.0<float(lv.get("price")or.0)<=(x+.002)and float(lv.get("size")or.0)>.0);m=max(.0,float(aX.get("volume24hr")or.0));a=max(m,float(aX.get("volumeNum")or aX.get("volume")or.0));t=any(k in aX for k in("volume24hr","volumeNum","volume","liquidityNum","acceptingOrders"))
   if aP<5. and t and a<25.:return(0,0,0,-2.)
   aV=int(.95<=a_<=x and(a_*a3)>=5. and aZ<=.008 and aU>=.94);aN=int(aP>=5. or m>=5e2 or(a2>=1e2 and(not t or a>=1e2)));aO=int(aT<=7200.)
   if.94<=aU<=.998 and aZ<=.008:aS=(1.-aU)if aP>=5. else min(.012,1.-aU);aQ=1.+min(1.5,.35*math.log10(1.+max(m,a*.5)/250.));aR=(aS/aT)*aQ*(1.25 if aP>=5. else(.6 if m>=5e2 else.2))
   else:aR=-1.
   return aV,aN,aO,aR
  e.sort(key=R,reverse=True)
  for aE,(mid,m,ver)in enumerate(e):
   if(aE&15)==15:await asyncio.sleep(0)
   T,ae=str(ver["win_token"]),str(ver["lose_token"]);n,aa=Y.get(T),Y.get(ae)
   if not n or not aa:continue
   aF=max(.0,float(ver.get("eff_liveness_sec")or 7200.)-float(ver.get("rem_challenge_sec")or 7200.));h,_=extract_best_bid(n.get("bids")or[]);u,_=extract_best_bid(aa.get("bids")or[]);Q,_=c._best_ask_sz(aa);H=bool(h>=.98 and u<=.002 and(Q>=.5 or Q<=.01))
   if not passes_uma_bond_dispute_guard(m,{**ver,"dual_book_consensus_confirmed":H}):continue
   O=classify_market_rule_dispute_risk(m);i=ab(m);z=any(k in m for k in("volume24hr","volumeNum","volume","liquidityNum","acceptingOrders"));I=max(.0,float(m.get("volumeNum")or m.get("volume")or.0),float(m.get("volume24hr")or.0));aj=max(.0,float(m.get("volume24hr")if m.get("volume24hr")is not None else I));n={**n,"_s2_meta":{"proposal_age_sec":round(float(ver.get("proposal_age_sec")if ver.get("proposal_age_sec")is not None else aF),1),"dispute_risk":bool(O["dispute_risk"]),"deterministic_clinch_verified":bool(not O["dispute_risk"]and H),"enable_partial_fak_single_leg_sweep":True,"reasons":list(O["reasons"]),"question":str(m.get("question")or"")[:120],"dual_book_consensus_confirmed":H,**({"volume24hr":round(aj,2),"volume_24hr":round(aj,2),"total_volume_usd":round(I,2)}if z else{}),**({"event_id":i}if i else{})}}
   if u>.008 or h<.94 or(Q<.5 and Q>.025):continue
   ah=sum(float(a.get("price",.0)or.0)*float(a.get("size",.0)or.0)for a in(n.get("asks")or[])if Z0(a,dict)and float(a.get("size",.0)or.0)>.0);g=bool(z and ah<5. and I<25.);q=float(ver["fee_rate"]);Z=float(ver["fee_exponent"]);W=(.9981 if q<=1e-9 else.9961)if b else.9956;y=walk_l2_book_asks_depth_capped(n.get("asks")or[],am,5. if b else BANKROLL_TICKETS["T100"]["BOND1_UMA_RESOLUTION_CARRY"],fee_rate=q,min_l1_usd=5. if b else 15.,max_ask_px=W,fee_exponent=Z);v=float(y["eff_px"])if y.get("filled")else None;c._record_market_telemetry(key=f"BOND1_SNAP_{mid}",min_interval_sec=60.,now_ts=K,sig=(v,h,u,ver["oo_state"]),payload={"type":"UMA_BOND_PROPOSAL_SNAP","market_id":mid,"question":str(m.get("question")or"")[:90],"domain":ver["domain"],"win_outcome":ver["win_outcome_name"],"oo_state":ver["oo_state"],"rem_challenge_sec":ver["rem_challenge_sec"],"win_ask_eff":v,"win_bid":h,"lose_bid":u});V=str(m.get("question")or f"Market {mid}");d=max(K+(9e2 if float(ver.get("rem_challenge_sec")or.0)<=.0 else 120.),float(ver["expiration_ts"]));M={"market_id":mid,"condition_id":str(m.get("conditionId")or""),"opp_token_id":ae,"fee_exponent":ver["fee_exponent"],"oo_state":ver["oo_state"],"proposer":ver["proposer"],"win_outcome_name":ver["win_outcome_name"],"expiration_ts":ver["expiration_ts"],"rem_challenge_sec":ver["rem_challenge_sec"],"domain":ver["domain"]};A=f"BOND1_{mid}";j=A not in c.entered_keys and A not in c.inflight_keys;ai=d-K;w=(float(ver["rem_challenge_sec"])if ver.get("rem_challenge_sec")is not None else max(.0,ai-6e2))
   if b:
    if q<=1e-9 and w<=7200.:l=.998
    else:l=.996
   else:l=.9955
   G=.998 if(b and w<=3600.)else(.9975 if(b and w<=7200.)else.995);au=round(1.-G,4);av=round(.2*q*((h*(1.-h))**Z),5)if(q>.0 and.0<h<1.)else.0;r=False
   if b and 180.<=float(ver.get("rem_challenge_sec")or.0)<=1500.:
    from src.polymarket_research.riskless_protocol_v2_expansion import score_uma_ready1_liveness_priority as S;J=.998 if q<=1e-9 else min(.996,l);al=S(ask_price=v if v is not None else min(J,h),remaining_liveness_sec=float(ver["rem_challenge_sec"]),disputed=False,proposal_bond_posted=True)
    if al is not None:
     if j:opps_out.append({"sleeve":"UMA_READY1_LIVENESS_PRIORITY","market":f"[UMA_READY1:{ver['domain']}] {V[:56]} ({ver['rem_challenge_sec']/60:.0f}m rem)","ask_vwap":al["ask_px"],"p_model":1.,"net_edge":al["net_edge_per_share"],"l1_usd":y["l1_usd"]if y.get("filled")else 25.,"close_ts":d})
     if y.get("filled")and v is not None and.95<=v<=J and u<=.008:r=bool(c.emit_live_single_leg_lock_candidate(sleeve_source="UMA_READY1_LIVENESS_PRIORITY",asset=str(ver["domain"]),dedupe_key=f"UMA_READY1_{mid}",pair_dedupe_key=A,token_id=T,opp_token_id=ae,market_id=mid,condition_id=str(m.get("conditionId")or""),side_label=str(ver["win_label"]),display_label=f"UMA_READY1 {ver['domain']} {ver['win_outcome_name']}",bk_win=n,bk_opp=aa,fee_rate=q,fee_exponent=Z,neg_risk=bool(m.get("negRisk")),close_ts=d,now_ts=K,max_lock_eff_px=J,max_opp_bid=.008,hold_to_maturity=True,p_model=1.,event_id=i))
   X=False;s=False;E=bool(y.get("filled")and v is not None and(.95<=v<=l)and round(1.-v,4)>=round(1.-l,4))
   if E:
    aw=round(1.-v,4)
    if j and v<=.9955 and float(y.get("spent_usd")or.0)>=19.5:opps_out.append({"sleeve":"BOND1_UMA_RESOLUTION_CARRY","market":f"[{ver['domain']}] {V[:65]} -> {ver['win_outcome_name']} ({ver['rem_challenge_sec']/60:.0f}m rem)","ask_vwap":v,"p_model":1.,"net_edge":aw,"l1_usd":y["l1_usd"],"close_ts":d})
    if not r:c.emit_live_single_leg_lock_candidate(sleeve_source="BOND1_UMA_RESOLUTION_CARRY",asset=str(ver["domain"]),dedupe_key=A,token_id=T,opp_token_id=ae,market_id=mid,condition_id=str(m.get("conditionId")or""),side_label=str(ver["win_label"]),display_label=f"{ver['domain']} {ver['win_outcome_name']}",bk_win=n,bk_opp=aa,fee_rate=q,fee_exponent=Z,neg_risk=bool(m.get("negRisk")),close_ts=d,now_ts=K,max_lock_eff_px=l,max_opp_bid=.008,hold_to_maturity=True,p_model=1.,event_id=i)
    if j and v<=.9955 and float(y.get("spent_usd")or.0)>=19.5:X=await c.open_shadow_position(sleeve="BOND1_UMA_RESOLUTION_CARRY",dedupe_key=A,asset_or_city=str(ver["domain"]),title=f"{V} [{ver['win_outcome_name']}]",side_label=str(ver["win_label"]),token_id=T,fee_rate=q,p_model=1.,close_ts=d,extra=M,tp_target_px=None,prefetched_book=n)
   if(not E and not X and not g and.94<=h<=G and u<=.008 and ai>=120.-1e-6):
    ao=dict(n);L=float(m.get("rewardsMaxSpread")or.0);ag=float(m.get("rewardsMinSize")or.0);p=bool(b and q<=1e-9 and not O["dispute_risk"]and L>=.005 and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_mkr_reward_complete_set_shield",True)));ao["_s2_meta"]={**(n.get("_s2_meta")or{}),"leg_a_fee_rate":q,"leg_a_fee_exponent":Z,**({"uma_proposed_verified":True,"deterministic_clinch_verified":True,"rewards_max_spread":L,"rewards_min_size":ag}if p else{})};s=bool(c.emit_live_single_leg_maker_lock_candidate(sleeve_source="MKR_REWARD_COMPLETE_SET_SHIELD"if p else"BOND1_UMA_RESOLUTION_CARRY",asset=str(ver["domain"]),dedupe_key=f"MKR_RW_SHIELD_{mid}"if p else f"BOND1_MKR_{mid}",pair_dedupe_key=A,token_id=T,opp_token_id=ae,market_id=mid,condition_id=str(m.get("conditionId")or""),side_label=str(ver["win_label"]),display_label=f"{ver['domain']} {ver['win_outcome_name']}",bk_win=ao,bk_opp=aa,neg_risk=bool(m.get("negRisk")),close_ts=d,now_ts=K,min_resting_bid=.94,max_resting_bid=G,min_maker_edge=au,max_opp_bid=.008,hold_to_maturity=True,p_model=1.,maker_rebate_ps=av,event_id=i))
    if j:
     ap=await c.post_shadow_maker_entry(sleeve="BOND1_UMA_RESOLUTION_CARRY",dedupe_key=A,asset=str(ver["domain"]),title=f"{V} [{ver['win_outcome_name']}]",side_label=str(ver["win_label"]),token_id=T,p_model=1.,close_ts=d,extra=M,prefetched_book=n)
     if ap:opps_out.append({"sleeve":"BOND1_UMA_RESOLUTION_CARRY","market":f"[MAKER:{ver['domain']}] {V[:58]} -> {ver['win_outcome_name']}","ask_vwap":h,"p_model":1.,"net_edge":round(1.-h,4),"l1_usd":extract_best_bid(n.get("bids")or[])[1],"close_ts":d})
   C=f"BOND2_{mid}";D=C not in c.entered_keys and C not in c.inflight_keys
   if(not(not b and C in c.entered_keys)and C not in c.inflight_keys and float(ver.get("proposal_age_sec")or.0)>=3600. and 180.<=float(ver.get("rem_challenge_sec")or.0)<=3300. and u<=.006 and h>=.95):
    P=c.__dict__.setdefault("uma_bond2_cache",{})
    if len(P)>512:P.clear()
    an=id(verify_bond2_moov2_final_hour_sync);af=P.get(mid)
    if af is not None and af[1]==an and(K-float(af[0]))<60.:f=af[2]
    else:f=await asyncio.to_thread(verify_bond2_moov2_final_hour_sync,m,None,K);P[mid]=(K,an,f)
    if f.get("verified"):
     ak=.9975 if b else.9962;aD=walk_l2_book_asks_depth_capped(n.get("asks")or[],BANKROLL_TICKETS["T1000"]["BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"],BANKROLL_TICKETS["T100"]["BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"],fee_rate=float(f["fee_rate"]),min_l1_usd=10. if b else 15.,max_ask_px=round(ak+1e-4,4),fee_exponent=float(f["fee_exponent"]))
     if aD.get("filled")and.95<=float(aD["eff_px"])<=ak:
      aB=float(aD["eff_px"]);aA=round(1.-aB,4)
      if aA>=(.0025 if b else.0038):
       if D:opps_out.append({"sleeve":"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY","market":f"[MOOv2_WL:{f['domain']}] {V[:60]} -> {f['win_outcome_name']} ({f['rem_challenge_sec']/60:.0f}m rem)","ask_vwap":aB,"p_model":1.,"net_edge":aA,"l1_usd":aD["l1_usd"],"close_ts":d})
       c.emit_live_single_leg_lock_candidate(sleeve_source="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",asset=str(f["domain"]),dedupe_key=C,token_id=T,opp_token_id=ae,market_id=mid,condition_id=str(m.get("conditionId")or""),side_label=str(f["win_label"]),display_label=f"MOOv2_WL {f['domain']} {f['win_outcome_name']}",bk_win={**n,"_s2_meta":{**(n.get("_s2_meta")or{}),"deterministic_clinch_verified":True}},bk_opp=aa,fee_rate=float(f["fee_rate"]),fee_exponent=float(f["fee_exponent"]),neg_risk=bool(m.get("negRisk")),close_ts=d,now_ts=K,max_lock_eff_px=ak,max_opp_bid=.006,hold_to_maturity=True,p_model=1.,event_id=i)
       if D:await c.open_shadow_position(sleeve="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",dedupe_key=C,asset_or_city=str(f["domain"]),title=f"{V} [MOOv2 Whitelisted {f['win_outcome_name']}]",side_label=str(f["win_label"]),token_id=T,fee_rate=float(f["fee_rate"]),p_model=1.,close_ts=d,extra={**M,"proposer_whitelisted":True,"oo_address":f["oo_address"]},tp_target_px=None,prefetched_book=n)
      elif b and not s and not g:c.emit_live_single_leg_maker_lock_candidate(sleeve_source="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",asset=str(f["domain"]),dedupe_key=f"{C}_MKR",pair_dedupe_key=C,token_id=T,opp_token_id=ae,market_id=mid,condition_id=str(m.get("conditionId")or""),side_label=str(f["win_label"]),display_label=f"MOOv2_WL Maker {f['domain']} {f['win_outcome_name']}",bk_win={**n,"_s2_meta":{**(n.get("_s2_meta")or{}),"deterministic_clinch_verified":True}},bk_opp=aa,neg_risk=bool(m.get("negRisk")),close_ts=d,now_ts=K,min_resting_bid=.95,max_resting_bid=.998,min_maker_edge=.002,max_opp_bid=.006,p_model=1.,event_id=i)
     elif b and not s and not g:c.emit_live_single_leg_maker_lock_candidate(sleeve_source="BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",asset=str(f["domain"]),dedupe_key=f"{C}_MKR",pair_dedupe_key=C,token_id=T,opp_token_id=ae,market_id=mid,condition_id=str(m.get("conditionId")or""),side_label=str(f["win_label"]),display_label=f"MOOv2_WL Maker {f['domain']} {f['win_outcome_name']}",bk_win={**n,"_s2_meta":{**(n.get("_s2_meta")or{}),"deterministic_clinch_verified":True}},bk_opp=aa,neg_risk=bool(m.get("negRisk")),close_ts=d,now_ts=K,min_resting_bid=.95,max_resting_bid=.998,min_maker_edge=.002,max_opp_bid=.006,p_model=1.,event_id=i)
 async def scan_nba_endgame_locks(c,opps_out,now_ts=None):
  C=float(now_ts if now_ts is not None else time.time())
  if not c.nba_games:return
  f=c.has_live_nba_window(C);E=any(Z1(g,"state","")=="in"and((int(Z1(g,"period",0)or 0)>=4 and float(Z1(g,"clock_sec",9999)or 9999)<=125.)or(int(Z1(g,"period",0)or 0)==2 and float(Z1(g,"clock_sec",9999)or 9999)<=15.)or bool(Z1(g,"is_halftime",False)))for g in(c.live_nba_board or[]))
  try:
   from src.polymarket_research.polymarket_direct_feeds import compute_adaptive_sports_poll_interval_sec as i;n=float(i(is_endgame_or_halftime=E,has_live_games=f))
   if not f:n=max(60.,n)
  except Z5:n=.75 if E else(5.5 if f else 120.)
  if c.single_scan or not c.live_nba_board or(C-c.last_espn_board_ts)>=n:
   B=await asyncio.to_thread(fetch_espn_nba_scoreboard_sync)
   if not c.single_scan and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes",{}).get("enable_official_league_direct_feeds",True)):
    try:from src.polymarket_research.polymarket_direct_feeds import(fetch_nba_cdn_scoreboard_sync as v,reconcile_nba_dual_source_boards as q);B=q(B,await asyncio.to_thread(v))
    except Z5:pass
   if B:c.live_nba_board=B;c.last_espn_board_ts=C
  if not c.live_nba_board:return
  j=[]
  for b in list(c.nba_games.values()):
   H=match_nba_live_game(b,c.live_nba_board)
   if H is None:continue
   d,O,P=H
   if d.state in("in","post"):c._record_market_telemetry(key=f"NBA_LIVE_{b.event_id}",min_interval_sec=30.,now_ts=C,sig=(d.state,d.period,int(d.clock_sec//10),O,P),payload={"type":"NBA_LIVE_SCORE_SNAP","event_id":b.event_id,"game":b.title,"state":d.state,"completed":d.completed,"period":d.period,"clock_sec":round(d.clock_sec,1),"score_a":O,"score_b":P,"source":d.source})
   for c_lk in evaluate_nba_endgame_locks(b,d,O,P):
    p=c_lk["leg"];K=f"SP2_{b.event_id}_{p.market_id}_{p.token_id[-8:]}"
    if K not in c.entered_keys and K not in c.inflight_keys:j.append((b,c_lk))
  if not j:await c._scan_sp4_live_nba_stat_locks(opps_out,C);return
  M=[t for _,c_lk in j for t in(c_lk["leg"].token_id,c_lk["leg"].opp_token_id)];I=await c.fetch_books_batch(M,timeout=3.);N=BANKROLL_TICKETS["T1000"]["SP2_NBA_ENDGAME_LOCK"]
  for b,c_lk in j:
   p=c_lk["leg"];k=I.get(p.token_id);y=I.get(p.opp_token_id)
   if not k or not y:continue
   l,_=extract_best_bid(y.get("bids")or[])
   if l>.18:continue
   a,w=extract_best_bid(k.get("bids")or[]);o=float(Z1(p,"fee_rate",.0)or.0);u=float(Z1(p,"fee_exponent",1.)or 1.);J=walk_l2_book_asks_depth_capped(k.get("asks")or[],N,BANKROLL_TICKETS["T100"]["SP2_NBA_ENDGAME_LOCK"],fee_rate=o,min_l1_usd=18.,max_ask_px=.9861,fee_exponent=u);m=float(c_lk["p_lock"]);e=max(C+6e2,float(b.settle_est_ts));h=f"SP2_{b.event_id}_{p.market_id}_{p.token_id[-8:]}";A={"event_id":b.event_id,"market_id":p.market_id,"condition_id":p.condition_id,"opp_token_id":p.opp_token_id,"mode":c_lk["mode"],"score_str":c_lk["score_str"],"cushion_pts":c_lk["cushion_pts"],"clock_sec":c_lk["clock_sec"],"period":c_lk["period"],"fee_exponent":u};x=False;F=bool(Z1(p,"neg_risk",False));r=str(c_lk.get("mode")or"")=="POST_BUZZER_FINAL";z={**k,"_s2_meta":{**(k.get("_s2_meta")or{}),"leg_a_fee_rate":o,"leg_a_fee_exponent":u,"clinch_mode":str(c_lk.get("mode")or""),**({"is_final":True,"deterministic_clinch_verified":True}if r else{})}}
   if J.get("filled"):
    s=float(J["eff_px"]);G=round(m-s,4)
    if l<=(1.-s)+.025 and(.78<=s<=.986)and G>=.012:
     if m>=.9992 and l<=.025:c.emit_live_single_leg_lock_candidate(sleeve_source="SP2_NBA_ENDGAME_LOCK",asset="NBA",dedupe_key=h,token_id=p.token_id,opp_token_id=p.opp_token_id,market_id=p.market_id,condition_id=p.condition_id,side_label=p.side_label,display_label=f"NBA {c_lk['score_str']} {p.display_label}",bk_win=z,bk_opp=y,fee_rate=o,fee_exponent=u,neg_risk=F,close_ts=e,now_ts=C,max_lock_eff_px=.988,max_opp_bid=.025,hold_to_maturity=True,p_model=m,event_id=str(b.event_id))
     opps_out.append({"sleeve":"SP2_NBA_ENDGAME_LOCK","market":f"NBA [{c_lk['mode']}] {c_lk['score_str']} -> {p.display_label}","ask_vwap":s,"p_model":m,"net_edge":G,"l1_usd":J["l1_usd"],"close_ts":e});x=await c.open_shadow_position(sleeve="SP2_NBA_ENDGAME_LOCK",dedupe_key=h,asset_or_city="NBA",title=f"{b.title} [{p.display_label} | {c_lk['mode']}]",side_label=p.side_label,token_id=p.token_id,fee_rate=o,p_model=m,close_ts=e,extra=A,tp_target_px=None,prefetched_book=k)
   if(not x and.72<=a<=.985 and l<=(1.-a)+.025 and(m-a)>=.012):
    if m>=.9992 and.94<=a<=.992 and l<=.025:L=round(.2*o*((a*(1.-a))**u),5)if o>.0 else.0;c.emit_live_single_leg_maker_lock_candidate(sleeve_source="SP2_NBA_ENDGAME_LOCK",asset="NBA",dedupe_key=f"{h}_MKR",pair_dedupe_key=h,token_id=p.token_id,opp_token_id=p.opp_token_id,market_id=p.market_id,condition_id=p.condition_id,side_label=p.side_label,display_label=f"NBA {c_lk['score_str']} {p.display_label}",bk_win=z,bk_opp=y,neg_risk=F,close_ts=e,now_ts=C,min_resting_bid=.94,max_resting_bid=.992,min_maker_edge=.008,max_opp_bid=.025,hold_to_maturity=True,p_model=m,maker_rebate_ps=L,event_id=str(b.event_id))
    D=await c.post_shadow_maker_entry(sleeve="SP2_NBA_ENDGAME_LOCK",dedupe_key=h,asset="NBA",title=f"{b.title} [{p.display_label} | {c_lk['mode']}]",side_label=p.side_label,token_id=p.token_id,p_model=m,close_ts=e,extra=A,prefetched_book=k,ttl_override_sec=45.)
    if D:opps_out.append({"sleeve":"SP2_NBA_ENDGAME_LOCK","market":f"[MAKER] NBA [{c_lk['mode']}] {c_lk['score_str']} -> {p.display_label}","ask_vwap":a,"p_model":m,"net_edge":round(m-a,4),"l1_usd":w,"close_ts":e})
  await c._scan_sp4_live_nba_stat_locks(opps_out,C)
 async def _scan_sp4_live_nba_stat_locks(b,opps_out,now):
  if(not b.nba_prop_slates and not b.nba_subperiod_slates)or not b.live_nba_board:return
  l=[];e=[];u=sorted(set(b.nba_prop_slates.keys())|set(b.nba_subperiod_slates.keys()))
  for A in u:
   I=b.nba_games.get(A)
   if I is None:continue
   w=match_nba_live_game(I,b.live_nba_board)
   if w is None or w[0].state not in("in","post"):continue
   R=w[0];d=str(R.game_id or"")
   if not d:continue
   j=b.nba_boxscore_cache.get(d);s=b.nba_ext_summary_cache.get(d)
   if j is not None and s is not None and(now-j[0])<12.:o=j[1];f=s[1]
   else:
    try:o,f=await asyncio.to_thread(fetch_espn_nba_full_summary_sync,d)
    except Z5:o,f={},{}
    b.nba_boxscore_cache[d]=(now,o);b.nba_ext_summary_cache[d]=(now,f)
   N=b.nba_prop_slates.get(A)
   if N is not None:
    r=f.get("play_stats")if Z0(f,dict)else None
    for g in evaluate_sp4_ingame_clinch_locks(N,R,o,play_stats=r):
     q=g["rung"];T=f"SP4_3A_{q.event_id}_{q.market_id}"
     if g.get("mode")=="SP4_LIVE_STAT_CLINCH"and not(b.single_scan or("fetch_json"in b.__dict__)):
      B=b._sp4_confirm_tracker.get(T);Q=int(g.get("current_stat")or 0)
      if B is None:b._sp4_confirm_tracker[T]=(now,Q);continue
      if(now-float(B[0]))<12.:continue
     if T not in b.entered_keys and T not in b.inflight_keys:l.append(g)
   H=b.nba_subperiod_slates.get(A)
   if H is not None and f:
    for a in evaluate_sp4_subperiod_and_ext_locks(H,f):
     i=f"SP4_SUB_LK_{A}_{a['market_id']}"
     if i not in b.entered_keys and i not in b.inflight_keys:e.append((i,a))
  m=[t for c in l for t in(c["rung"].yes_token,c["rung"].no_token)]+[t for _,V in e for t in(V["token_id"],V["opp_token_id"])]
  if not m:return
  n=await b.fetch_books_batch(sorted(set(m)),timeout=3.)
  for g in l:
   q=g["rung"];J,O=n.get(q.yes_token),n.get(q.no_token)
   if not J or not O:continue
   L,_=extract_best_bid(O.get("bids")or[])
   if L>.04:continue
   F=float(Z1(q,"fee_rate",.0)or.0);E=float(Z1(q,"fee_exponent",1.)or 1.);P=walk_l2_book_asks_depth_capped(J.get("asks")or[],BANKROLL_TICKETS["T1000"]["SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK"],BANKROLL_TICKETS["T100"]["SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK"],fee_rate=F,min_l1_usd=15.,max_ask_px=.9881,fee_exponent=E)
   if P.get("filled"):
    S=float(P["eff_px"]);K=float(g["p_lock"]);U=round(K-S,4)
    if.72<=S<=.988 and U>=.012:T=f"SP4_3A_{q.event_id}_{q.market_id}";k=max(now+6e2,float(q.settle_est_ts));opps_out.append({"sleeve":"SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK","market":f"NBA [{g['mode']}] {q.player_name} {q.stat_type}={g['current_stat']} > {q.line}","ask_vwap":S,"p_model":K,"net_edge":U,"l1_usd":P["l1_usd"],"close_ts":k});b.emit_live_single_leg_lock_candidate(sleeve_source="SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",asset="NBA",dedupe_key=T,token_id=q.yes_token,opp_token_id=q.no_token,market_id=q.market_id,condition_id=q.condition_id,side_label="YES",display_label=f"{q.player_name} {q.stat_type} O{q.line} ({g['current_stat']})",bk_win=J,bk_opp=O,fee_rate=F,fee_exponent=E,neg_risk=False,close_ts=k,now_ts=now,max_lock_eff_px=.988,max_opp_bid=.025,hold_to_maturity=True,p_model=K);await b.open_shadow_position("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK",T,"NBA_PROP",f"{q.game_title} [{q.player_name} {q.stat_type} O{q.line} (cur={g['current_stat']})]","YES",q.yes_token,F,K,k,{"market_id":q.market_id,"condition_id":q.condition_id,"opp_token_id":q.no_token,"mode":g["mode"],"stat_val":g["current_stat"],"fee_exponent":E},prefetched_book=J)
  for i,a in e:
   v,x=n.get(a["token_id"]),n.get(a["opp_token_id"])
   if not v or not x:continue
   C,_=extract_best_bid(x.get("bids")or[])
   if C>.04:continue
   z=float(a.get("fee_rate",.0)or.0);y=float(a.get("fee_exponent",1.)or 1.);G=walk_l2_book_asks_depth_capped(v.get("asks")or[],BANKROLL_TICKETS["T1000"]["SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"],BANKROLL_TICKETS["T100"]["SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"],fee_rate=z,min_l1_usd=15.,max_ask_px=.9881,fee_exponent=y)
   if G.get("filled"):
    D=float(G["eff_px"]);p=float(a["p_lock"]);M=round(p-D,4)
    if.72<=D<=.988 and M>=.012:
     h=max(now+6e2,float(a["close_ts"]));opps_out.append({"sleeve":"SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION","market":f"NBA [{a['mode']}] {a['display_label']}","ask_vwap":D,"p_model":p,"net_edge":M,"l1_usd":G["l1_usd"],"close_ts":h})
     if b._can_emit_zero_loss_math_live("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",h,now,p_model=p):b.emit_live_single_leg_lock_candidate(sleeve_source="SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",asset="NBA",dedupe_key=i,token_id=str(a["token_id"]),opp_token_id=str(a["opp_token_id"]),market_id=str(a["market_id"]),condition_id=str(a["condition_id"]),side_label=str(a["side_label"]),display_label=str(a["display_label"]),bk_win=v,bk_opp=x,fee_rate=z,fee_exponent=y,neg_risk=bool(a.get("neg_risk",False)),close_ts=h,now_ts=now,max_lock_eff_px=.988,max_opp_bid=.025,hold_to_maturity=True,p_model=p)
     await b.open_shadow_position("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",i,"NBA_SUBPERIOD",a["display_label"],str(a["side_label"]),str(a["token_id"]),z,p,h,{"market_id":a["market_id"],"condition_id":a["condition_id"],"opp_token_id":a["opp_token_id"],"mode":a["mode"],"fee_exponent":y},prefetched_book=v)
 async def scan_protocol_v2_expansion_opportunities(self,opps_out,now_ts=None):from src.polymarket_research.riskless_protocol_v2_expansion import run_protocol_v2_daemon_scan as a;await a(self,opps_out,now_ts=now_ts)
 async def scan_v6_riskless_expansion_opportunities(e,opps_out,now_ts=None):
  from src.polymarket_research.riskless_expansion_v6_engines import run_v6_expansion_alpha124_scan as n;C=set(e.open_positions.keys());await n(e,opps_out,now_ts=now_ts)
  if e.single_scan:return
  j=float(now_ts if now_ts is not None else time.time());s=[pid for pid in e.open_positions.keys()if pid not in C]
  if not s:return
  async def a(mid_q,tok_q):
   ae=(Z1(e,"uma_proposed_markets",None)or{}).get(mid_q)
   if not Z0(ae,dict):
    for af in Z1(e,"zerofee_general_binaries",None)or():
     if Z0(af,dict)and str(af.get("market_id")or"")==mid_q:al,ak=str(af.get("yes_token_id")or""),str(af.get("no_token_id")or"");aj=ak if al==tok_q else(al if ak==tok_q else"");return str(af.get("condition_id")or""),aj,bool(af.get("neg_risk"))
    ah=await e.fetch_json(f"{GAMMA_URL}/markets?id={mid_q}",timeout=2.5);ae=ah[0]if(Z0(ah,list)and ah and Z0(ah[0],dict))else{}
   ai=str(ae.get("conditionId")or ae.get("condition_id")or"").strip();ad=ae.get("clobTokenIds")
   if Z0(ad,str)and ad.strip().startswith("["):
    try:ad=json.loads(ad)
    except Z5:ad=[]
   ag=""
   if Z0(ad,(list,tuple))and len(ad)>=2:ag=str(ad[1]if str(ad[0])==tok_q else ad[0]).strip()
   return ai,ag,bool(ae.get("negRisk"))
  for K in s:
   try:
    b=e.open_positions.get(K)
    if not Z0(b,dict):continue
    H=str(b.get("sleeve")or"").strip();d=(b.get("extra")or{}).get("legs")or[]
    if not d or not all(Z0(lg,dict)and str(lg.get("venue")or"polymarket").lower()=="polymarket"for lg in d):continue
    c=float(b.get("close_ts")or(j+3600.));p=str(b.get("asset_or_city")or"POLY");y=str(b.get("dedupe_key")or K)
    if H=="BOND3_MULTISOURCE_DEAD_SPLIT"and len(d)==1:
     E=d[0];i=str(E.get("token_id")or"").strip();r=str(E.get("market_id")or"").strip()
     if not i or not r or r in("6707502","6707503"):continue
     u=str(E.get("condition_id")or"").strip();f=str(E.get("opp_token_id")or"").strip();O=bool(E.get("neg_risk",False))
     if not u or not f:U,W,V=await a(r,i);u=u or U;f=f or W;O=O or V
     if not f or f==i:continue
     J=await e.fetch_books_batch([i,f],timeout=2.5);M,L=J.get(i),J.get(f)
     if M and L:
      h=str(E.get("side")or b.get("side")or"YES");g=str(b.get("title")or f"BOND3 {r}")[:64];x=max(.999,float(b.get("p_model_entry")or.9995));B=e.emit_live_single_leg_lock_candidate(sleeve_source="BOND3_MULTISOURCE_DEAD_SPLIT",asset=p,dedupe_key=f"LIVE_{y}",token_id=i,opp_token_id=f,market_id=r,condition_id=u,side_label=h,display_label=g,bk_win=M,bk_opp=L,fee_rate=float(E.get("fee_rate")or.0),fee_exponent=float(E.get("fee_exponent")or 1.),neg_risk=O,close_ts=c,now_ts=j,max_lock_eff_px=.996,max_opp_bid=.02,hold_to_maturity=True,p_model=x)
      if(not B and Z2(e,"emit_live_single_leg_maker_lock_candidate")and(c-j)>120.):
       G,_=extract_best_bid(M.get("bids")or[]);F,_=extract_best_bid(L.get("bids")or[])
       if.94<=G<=.996 and F<=.008:e.emit_live_single_leg_maker_lock_candidate(sleeve_source="BOND3_MULTISOURCE_DEAD_SPLIT",asset=p,dedupe_key=f"LIVE_{y}_MKR",pair_dedupe_key=f"LIVE_{y}",token_id=i,opp_token_id=f,market_id=r,condition_id=u,side_label=h,display_label=f"BOND3 Maker {g}"[:64],bk_win=M,bk_opp=L,neg_risk=O,close_ts=c,now_ts=j,min_resting_bid=.94,max_resting_bid=.996,min_maker_edge=.004,max_opp_bid=.008,hold_to_maturity=True,p_model=x)
    elif H in{"TAIL_BOUNDARY_001_ARB","YIELD_STACKED_CARRY_BOX"}and len(d)==2:
     l,m=d[0],d[1];v,w=str(l.get("token_id")or"").strip(),str(m.get("token_id")or"").strip();Q,R=str(l.get("market_id")or"").strip(),str(m.get("market_id")or"").strip()
     if not v or not w or v==w or not Q or not R or{Q,R}&{"6707502","6707503"}:continue
     k=Q==R;P="COMPLETE_SET"if k else"BARRIER_MONO";t=str(l.get("condition_id")or"").strip();q=str(m.get("condition_id")or"").strip();z=w if k else str(l.get("opp_token_id")or"").strip();A=v if k else str(m.get("opp_token_id")or"").strip();N,D=bool(l.get("neg_risk",False)),bool(m.get("neg_risk",False))
     if not t or not z:X,ab,Z=await a(Q,v);t,z,N=t or X,z or ab,N or Z
     if k:q,D=q or t,D or N
     elif not q or not A:Y,ac,aa=await a(R,w);q,A,D=q or Y,A or ac,D or aa
     I=await e.fetch_books_batch([v,w],timeout=2.5);S,T=I.get(v),I.get(w)
     if S and T:from src.polymarket_research.riskless_protocol_v2_expansion import guard_and_emit_v6_two_leg_box as o;o(e,sleeve_source=H,box_type=P,asset=p,dedupe_key=f"LIVE_{y}",leg_a={"token_id":v,"opp_token_id":z,"label":str(l.get("side")or"YES"),"side":str(l.get("side")or"YES"),"market_id":Q,"condition_id":t,"fee_rate":float(l.get("fee_rate")or.0),"fee_exponent":float(l.get("fee_exponent")or 1.),"neg_risk":N,"end_ts":c},leg_b={"token_id":w,"opp_token_id":A,"label":str(m.get("side")or"NO"),"side":str(m.get("side")or"NO"),"market_id":R,"condition_id":q,"fee_rate":float(m.get("fee_rate")or.0),"fee_exponent":float(m.get("fee_exponent")or 1.),"neg_risk":D,"end_ts":c},bk_a=S,bk_b=T,close_ts=c,now_ts=j,same_m=bool(k))
   except Z5:pass
 async def _run_gatling_fast_gun_loop(g):
  b=.0;c=.0
  while True:
   try:
    a=time.time();e=math.ceil(a/3e2)*3e2-a
    if e<=65. and(a-g.last_usd_sample_ts)>=.95:g.record_usd_spot_samples(a)
    f=GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes")or{};k=bool(not is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK")and(f.get("enable_s2_twap_lock_live",False)or f.get("enable_s2_twap_live",False)));d=(3.6<=e<=39.)and k;m=.08 if d else(.85 if(3.6<=e<=39.)else 2.)
    if(3.6<=e<=92.)and(a-c)>=m:c=a;i=[];await g.scan_exact_twap_locks(i,now_ts=a)
    j=(time.monotonic()-float(g.__dict__.get("_last_main_loop_subscan_mono")or.0))>=.75
    if j and g.is_in_same_oracle_overlap_window(a)and(a-b)>=.35:
     l=g.__dict__.setdefault("_d1_fast_scan_lock",asyncio.Lock())
     if not l.locked():
      b=a
      async with l:h=[];await g.scan_same_oracle_dominance_boxes(h,now_ts=a)
    await asyncio.sleep(.06 if d else.3)
   except asyncio.CancelledError:break
   except Z5:await asyncio.sleep(.5)
 async def _run_bg_nba_endgame(b):
  try:a=[];await b.scan_nba_endgame_locks(a);b.cached_nba_endgame_opps=a
  except Z5 as c:logger.warning(f"Background NBA endgame scan notice: {c}")
 @staticmethod
 def _tradfi_sports_scan_cadence_sec(now_ts=.0):return 5.
 async def _run_bg_tradfi_sports(b):
  a=[]
  try:await b.scan_tradfi_and_sports_markets(a)
  except Z5 as e:logger.warning(f"Background TradFi/Sports scan notice: {e}")
  try:await b.scan_protocol_v2_expansion_opportunities(a)
  except Z5 as c:logger.warning(f"Background Protocol V2 scan notice: {c}")
  try:await b.scan_v6_riskless_expansion_opportunities(a)
  except Z5 as d:logger.warning(f"Background v6 Riskless Expansion scan notice: {d}")
  b.cached_tradfi_sports_opps=a
 async def _run_bg_uma_bonds(c):
  a=[]
  try:await c.scan_uma_resolution_bonds(a);c.cached_uma_bond_opps=a
  except Z5 as b:logger.warning(f"Background UMA bond scan notice: {b}")
 async def run_forever(a):
  logger.info("Starting Polymarket Alpha-124 Unified Shadow Daemon (Gatling High-Vol Machine Gun: S2 Live TWAP Lock + 9-Asset D1 + Protocol V2 Expansion)...")
  try:
   if not a.single_scan and(a._bg_clob_ws_task is None or a._bg_clob_ws_task.done()):a._bg_clob_ws_task=asyncio.create_task(a._run_clob_d1_ws_loop())
   if not a.single_scan and a._chainlink_ws is not None and(a._bg_chainlink_ws_task is None or a._bg_chainlink_ws_task.done()):a._bg_chainlink_ws_task=asyncio.create_task(a._chainlink_ws.run_forever())
   if not a.single_scan and PythHermesStream is not None:
    try:
     if Z1(a,"_pyth_hermes_stream",None)is None:a._pyth_hermes_stream=PythHermesStream()
     R=Z1(a,"_bg_pyth_hermes_task",None)
     if R is None or R.done():a._bg_pyth_hermes_task=asyncio.create_task(a._pyth_hermes_stream.run_forever())
    except Z5:pass
   if not a.single_scan and PolygonScopedLogsWs is not None:
    try:
     if Z1(a,"_polygon_logs_ws",None)is None:
      a._polygon_logs_ws=PolygonScopedLogsWs()
      try:from src.polymarket_research.uma_nba_endgame_engine import set_shared_polygon_logs_ws as A;A(a._polygon_logs_ws)
      except Z5:pass
      try:from src.polymarket_research.riskless_protocol_v2_expansion import set_shared_protocol_v2_polygon_logs_ws as i;i(a._polygon_logs_ws)
      except Z5:pass
     S=Z1(a,"_bg_polygon_logs_ws_task",None)
     if S is None or S.done():a._bg_polygon_logs_ws_task=asyncio.create_task(a._polygon_logs_ws.run_forever())
    except Z5:pass
   j=Z1(a,"_bg_gatling_fast_task",None)
   if not a.single_scan and(j is None or j.done()):a._bg_gatling_fast_task=asyncio.create_task(a._run_gatling_fast_gun_loop())
   E=Z1(a,"_bg_state_hb_task",None)
   if not a.single_scan and(E is None or E.done()):a._bg_state_hb_task=asyncio.create_task(a._run_bg_state_heartbeat())
   while True:
    y=time.time();a.__dict__["_last_main_loop_tick_mono"]=time.monotonic();a.cycle_count+=1
    if not a.single_scan:from src.polymarket_research.riskless_protocol_v2_expansion import maintain_alpha124_runtime_health as q;q(a,y)
    if not a.single_scan and(y-float(Z1(a,"_last_live_eq_poll_ts",.0)or.0))>=30.:
     a._last_live_eq_poll_ts=y
     try:
      v=LIVE_POLYMARKET_DIR/"live_harvester_state.json"
      if v.exists()and(y-v.stat().st_mtime)<=6e2:
       U=json.loads(v.read_text(encoding="utf-8"));Q=a._extract_reconciled_live_equity_usd(U)
       if Q>.0:a.live_account_equity_usd=Q
     except Z5:pass
    await a.update_crypto_spots()
    if not a.weather_events or a.single_scan:
     await a.discover_all_markets()
     if not a.single_scan:a.__dict__["_last_mem_evict_ts"]=time.time();a._evict_stale_caches(now_ts=time.time())
    elif(y-a.last_discovery_ts)>=3e2 and(a._bg_discovery_task is None or a._bg_discovery_task.done()):a.last_discovery_ts=y;a._bg_discovery_task=asyncio.create_task(a._run_bg_discovery())
    if not a.single_scan and(y-float(a.__dict__.get("_last_mem_evict_ts")or.0))>=60.:a.__dict__["_last_mem_evict_ts"]=y;a._evict_stale_caches(now_ts=y)
    n=[]if a.riskless_bridge_only else a.poll_fresh_shock_triggers(now_ts=y)
    if n:x=[];await a.handle_shock_triggers(n,x,now_ts=y);a.cached_shock_opps=x
    l=[];p=[];w=[];D=[];await a.scan_same_oracle_dominance_boxes(l);await a.scan_exact_twap_locks(p)
    if not a.riskless_bridge_only:await a.scan_s5m_chainlink_sniper(w)
    if not a.riskless_bridge_only or a.pending_preopen_straddles:await a.scan_and_manage_preopen_maker_straddles(D)
    if a.single_scan:m=[];await a.scan_multistrike_markets(m);await a.scan_daily_updown_locks(m);await a.scan_barrier_markets(m);a.cached_mid_opps=m;M=[];await a.scan_weather_markets(M);a.cached_weather_opps=M;u=[];await a.scan_tradfi_and_sports_markets(u);await a.scan_protocol_v2_expansion_opportunities(u);await a.scan_v6_riskless_expansion_opportunities(u);a.cached_tradfi_sports_opps=u;G=[];await a.scan_nba_endgame_locks(G);a.cached_nba_endgame_opps=G
    else:
     I=6. if a.has_live_nba_window(y)else 120.
     if(y-a.last_nba_endgame_scan_ts)>=I and(a._bg_nba_task is None or a._bg_nba_task.done()):a.last_nba_endgame_scan_ts=y;a._bg_nba_task=asyncio.create_task(a._run_bg_nba_endgame())
     if(y-a.last_crypto_mid_scan_ts)>=18. and(a._bg_mid_task is None or a._bg_mid_task.done()):a.last_crypto_mid_scan_ts=y;a._bg_mid_task=asyncio.create_task(a._run_bg_mid_crypto())
     a.__dict__["_uma_bg_loop_active"]=True
     if(y-float(Z1(a,"last_uma_bond_scan_ts",.0)or.0))>=18. and(a._bg_uma_task is None or a._bg_uma_task.done()):a.last_uma_bond_scan_ts=y;a._bg_uma_task=asyncio.create_task(a._run_bg_uma_bonds())
     z=a._tradfi_sports_scan_cadence_sec(y)
     if(y-a.last_tradfi_sports_scan_ts)>=z and(a._bg_tradfi_task is None or a._bg_tradfi_task.done()):a.last_tradfi_sports_scan_ts=y;a._bg_tradfi_task=asyncio.create_task(a._run_bg_tradfi_sports())
     k=int((y//60)%60);f=(k>=49 or k<=6 or 19<=k<=35);s=12. if(f and a.weather_events)else 60.
     if(y-a.last_weather_scan_ts)>=s and(a._bg_weather_task is None or a._bg_weather_task.done()):a.last_weather_scan_ts=y;a._bg_weather_task=asyncio.create_task(a._run_bg_weather())
    V=(p+l+w+D+a.cached_shock_opps+a.cached_mid_opps+a.cached_nba_endgame_opps+a.cached_tradfi_sports_opps+a.cached_uma_bond_opps+a.cached_weather_opps);await a.manage_pending_maker_orders();await a.manage_pending_zero_fee_maker_anchors();await a.manage_open_positions();await a.write_state_files_async(V);logger.info(f"[Cycle {a.cycle_count}] BTC=${a.spots.get('BTC',0):,.1f} ETH=${a.spots.get('ETH',0):,.1f} | Monitored(W={len(a.weather_events)}, B={len(a.barrier_rungs)}, M={len(a.strike_ladders)}, NR={len(a.negrisk_ladders)}, PythH={len(a.pyth_barrier_rungs)}, PythC={len(a.pyth_close_ladders)}, NBA={len(a.nba_games)}/{len(a.live_nba_board)}live(SP4={len(a.nba_prop_slates)},SP4+={len(a.nba_subperiod_slates)},EM={len(a.lp1_nba_em_bundles)}), SP3={len(a.multi_sport_games)}(NFLEM={len(a.lp1_nfl_em_bundles)}), SOC1={len(a.soccer_trees)}, TEN1={len(a.tennis_specs)}, API1={len(a.esports_bo3_specs)}, BOP={len(a.lp1_bop_legs)//2}, LP2={len(a.lp2_implication_groups)}, CAL1={len(a.cal1_ladders)}, UMA={len(a.uma_proposed_markets)}, NR0={len(a.negrisk_zero_slates)}, NRC={len(a.negrisk_convert_slates)}, TW={len(a.counting_slates)}, FOMC={len(a.fomc_truth_legs)//2}, OS={len(a.oil_senate_truth_legs)//2}, D2={len(a.hourly_12pm_markets)}, U1={len(a.daily_updown_markets)}, D={len(a.dominance_pairs)}, D4h={len(a.dominance_4h_pairs)}, S5m={len(a.s5m_candles)}, P1={len(a.preopen_15m_candles)}, S2={len(a.twap_candles)}) | MakerPend={len(a.pending_maker_orders)} ZFAncPend={len(a.pending_zero_fee_maker_anchors)} PreOpenPend={len(a.pending_preopen_straddles)} OpenPos={len(a.open_positions)} ClosedPos={len(a.closed_positions)} | TopOpps={len(a.top_opportunities)}")
    if a.single_scan:break
    t=time.time();from src.polymarket_research.riskless_protocol_v2_expansion import compute_min_4h_boundary_rem_sec as r;L=r(t);e=not is_shadow_sleeve_quarantined("S2_EXACT_TWAP_LOCK")
    if e and a.is_in_exact_twap_lock_window(t):c=3.
    elif a.is_in_same_oracle_overlap_window(t):c=3.5
    elif a.pending_zero_fee_maker_anchors:c=4.
    elif 8.<=L<=905. or a.pending_preopen_straddles or a.has_live_sports_window(t):c=6.
    else:c=12.
    F=y+max(2.,c);b=y
    while True:
     d=time.time()
     if d>=F:break
     o=a._ws_d1_wakeup.is_set()
     if o:a._ws_d1_wakeup.clear()
     g=a._ws_nr_wakeup.is_set()
     if g:a._ws_nr_wakeup.clear()
     a.__dict__["_last_main_loop_subscan_mono"]=time.monotonic();K=.12 if o else 1.2
     if a.is_in_same_oracle_overlap_window(d)and(d-b)>=K:
      b=d;h=[];await a.scan_same_oracle_dominance_boxes(h,now_ts=d)
      if h:l=h
      if a.pending_zero_fee_maker_anchors:await a.manage_pending_zero_fee_maker_anchors(now_ts=d)
     elif(a.pending_maker_anchors or a.pending_zero_fee_maker_anchors)and(d-b)>=.5:
      b=d
      if a.pending_maker_anchors:await a.manage_pending_maker_anchors(now_ts=d)
      if a.pending_zero_fee_maker_anchors:await a.manage_pending_zero_fee_maker_anchors(now_ts=d)
     if g and(d-Z1(a,"_last_fast_nr_subscan",.0))>=.25:a._last_fast_nr_subscan=d;await a._scan_ws_reactive_negrisk_arbs(d)
     O=math.ceil(d/3e2)*3e2-d
     if e and O<=65. and(d-a.last_usd_sample_ts)>=1.:a.record_usd_spot_samples(d)
     H=[]if a.riskless_bridge_only else a.poll_fresh_shock_triggers(now_ts=d)
     if H:
      C=set(a.pending_maker_orders);J=len(a.open_positions);B=[];await a.handle_shock_triggers(H,B,now_ts=d)
      if B:a.cached_shock_opps=B
      if B or set(a.pending_maker_orders)!=C or len(a.open_positions)!=J:await a.write_state_files_async(p+l+w+D+a.cached_shock_opps+a.cached_mid_opps+a.cached_nba_endgame_opps+a.cached_tradfi_sports_opps+a.cached_weather_opps)
     if e and c>3. and a.is_in_exact_twap_lock_window(d):break
     P=min(.2,max(.03,F-time.time()))
     try:await asyncio.wait_for(a._ws_d1_wakeup.wait(),timeout=P)
     except asyncio.TimeoutError:pass
  finally:
   for N in(Z1(a,"_bg_state_hb_task",None),Z1(a,"_bg_gatling_fast_task",None),a._bg_chainlink_ws_task,a._bg_clob_ws_task,a._bg_discovery_task,a._bg_mid_task,a._bg_tradfi_task,a._bg_weather_task,a._bg_nba_task):
    if N is not None and not N.done():
     N.cancel()
     try:await N
     except BaseException:pass
   if a.session and not a.session.closed:await a.session.close()
   T=a.__dict__.pop("_state_io_executor",None)
   if T is not None:
    try:T.shutdown(wait=True)
    except Z5:pass
def main():
 _attach_daemon_log_file_handler();a=argparse.ArgumentParser(description="Polymarket Alpha-124 Shadow Daemon");a.add_argument("--single-scan",action="store_true",help="Run one full scan cycle and exit");a.add_argument("--riskless-bridge-only",action="store_true",help="Skip quarantined directional shock/sniper scans & disk telemetry");c=a.parse_args()
 if os.name!="nt":
  try:import uvloop;uvloop.install()
  except Z5:pass
 b=Alpha124ShadowDaemon(single_scan=c.single_scan,riskless_bridge_only=c.riskless_bridge_only);asyncio.run(b.run_forever())
if __name__=="__main__":main()
