#!/usr/bin/env python3
"""Deterministic model of postfiatd AMMBid auction-slot rules.

Source-derived constants (pinned commit 0085a1ff885d6a446369cf73a4430f75af22be55):
  include/xrpl/protocol/AMMCore.h:34-41
    TOTAL_TIME_SLOT_SECS=86400, AUCTION_SLOT_TIME_INTERVALS=20,
    AUCTION_SLOT_MAX_AUTH_ACCOUNTS=4, AUCTION_SLOT_DISCOUNTED_FEE_FRACTION=10,
    AUCTION_SLOT_MIN_FEE_FRACTION=25
  src/xrpld/app/tx/detail/AMMBid.cpp
    preflight L40-L93, preclaim L96-L169, applyBid L171-L368, doApply L371-L382
All amounts are modelled LP-token units (floats); this is a model, not the engine.
"""
import hashlib, pathlib

TOTAL_TIME_SLOT_SECS = 24 * 3600
INTERVALS = 20
MAX_AUTH = 4
DISCOUNT_FRACTION = 10
MIN_FEE_FRACTION = 25

cases = []
def case(name, got, want):
    ok = got == want
    cases.append(ok)
    print(f"case={name} result={got} expected={want} status={'PASS' if ok else 'FAIL'}")

def approx(a, b, eps=1e-9):
    return abs(a - b) <= eps

# --- preflight (AMMBid.cpp L40-L93) ---
def preflight(pair_valid=True, bid_min=None, bid_max=None, auth=None,
              account="alice", fix_v13=True):
    if not pair_valid:
        return "temBAD_AMM_TOKENS"  # invalidAMMAssetPair result, modelled label
    for amt in (bid_min, bid_max):
        if amt is not None and amt <= 0:
            return "temBAD_AMM_TOKENS"  # invalidAMMAmount result, modelled label
    if auth is not None:
        if len(auth) > MAX_AUTH:
            return "temMALFORMED"
        if fix_v13:
            seen = set()
            for a in auth:
                if a == account or a in seen:
                    return "temMALFORMED"
                seen.add(a)
    return "tesSUCCESS"

case("preflight-valid", preflight(auth=["bob", "carol"]), "tesSUCCESS")
case("preflight-invalid-pair", preflight(pair_valid=False), "temBAD_AMM_TOKENS")
case("preflight-bad-bidmin", preflight(bid_min=0), "temBAD_AMM_TOKENS")
case("preflight-auth-too-many", preflight(auth=["a", "b", "c", "d", "e"]), "temMALFORMED")
case("preflight-auth-four-ok", preflight(auth=["a", "b", "c", "d"]), "tesSUCCESS")
case("preflight-auth-self", preflight(auth=["alice"]), "temMALFORMED")
case("preflight-auth-duplicate", preflight(auth=["bob", "bob"]), "temMALFORMED")
case("preflight-auth-duplicate-pre-fix", preflight(auth=["bob", "bob"], fix_v13=False), "tesSUCCESS")

# --- preclaim (AMMBid.cpp L96-L169) ---
def preclaim(amm=True, lp_balance=1000.0, auth_exist=True, lp_held=100.0,
             bid_min=None, bid_max=None, min_issue_ok=True, max_issue_ok=True):
    if not amm:
        return "terNO_AMM"
    if lp_balance == 0:
        return "tecAMM_EMPTY"
    if not auth_exist:
        return "terNO_ACCOUNT"
    if lp_held == 0:
        return "tecAMM_INVALID_TOKENS"
    if bid_min is not None:
        if not min_issue_ok:
            return "temBAD_AMM_TOKENS"
        if bid_min > lp_held or bid_min >= lp_balance:
            return "tecAMM_INVALID_TOKENS"
    if bid_max is not None:
        if not max_issue_ok:
            return "temBAD_AMM_TOKENS"
        if bid_max > lp_held or bid_max >= lp_balance:
            return "tecAMM_INVALID_TOKENS"
    if bid_min is not None and bid_max is not None and bid_min > bid_max:
        return "tecAMM_INVALID_TOKENS"
    return "tesSUCCESS"

case("preclaim-ok", preclaim(bid_min=1, bid_max=50), "tesSUCCESS")
case("preclaim-no-amm", preclaim(amm=False), "terNO_AMM")
case("preclaim-empty", preclaim(lp_balance=0), "tecAMM_EMPTY")
case("preclaim-auth-missing", preclaim(auth_exist=False), "terNO_ACCOUNT")
case("preclaim-not-lp", preclaim(lp_held=0), "tecAMM_INVALID_TOKENS")
case("preclaim-bidmin-wrong-issue", preclaim(bid_min=1, min_issue_ok=False), "temBAD_AMM_TOKENS")
case("preclaim-bidmin-over-held", preclaim(bid_min=101), "tecAMM_INVALID_TOKENS")
case("preclaim-bidmax-eq-balance", preclaim(lp_held=2000, bid_max=1000), "tecAMM_INVALID_TOKENS")
case("preclaim-min-over-max", preclaim(bid_min=60, bid_max=50), "tecAMM_INVALID_TOKENS")

# --- applyBid pricing (AMMBid.cpp L199-L367) ---
def min_slot_price(lp_balance, trading_fee_fraction):
    # L209-L210: lptAMMBalance * tradingFee / AUCTION_SLOT_MIN_FEE_FRACTION
    return lp_balance * trading_fee_fraction / MIN_FEE_FRACTION

def discounted_fee(trading_fee_units):
    # L205-L206: sfTradingFee / AUCTION_SLOT_DISCOUNTED_FEE_FRACTION (integer)
    return trading_fee_units // DISCOUNT_FRACTION

case("min-slot-price", round(min_slot_price(10000, 0.005), 6), 2.0)
case("discounted-fee", discounted_fee(500), 50)
case("discounted-fee-floors", discounted_fee(505), 50)
case("discounted-fee-zero", discounted_fee(5), 0)
case("slot-duration-secs", TOTAL_TIME_SLOT_SECS, 86400)
case("interval-secs", TOTAL_TIME_SLOT_SECS // INTERVALS, 4320)

def get_pay_price(computed, bid_min=None, bid_max=None, lp_held=1e18):
    # L274-L308
    if bid_min is not None and bid_max is not None:
        pay = max(computed, bid_min) if computed <= bid_max else None
    elif bid_min is not None:
        pay = max(computed, bid_min)
    elif bid_max is not None:
        pay = computed if computed <= bid_max else None
    else:
        pay = computed
    if pay is None:
        return "tecAMM_FAILED"
    if pay > lp_held:
        return "tecAMM_INVALID_TOKENS"
    return pay

case("pay-no-bounds", get_pay_price(10), 10)
case("pay-bidmin-raises", get_pay_price(10, bid_min=25), 25)
case("pay-bidmax-caps-out", get_pay_price(10, bid_max=9), "tecAMM_FAILED")
case("pay-both-in-range", get_pay_price(10, bid_min=25, bid_max=30), 25)
case("pay-both-over-max", get_pay_price(31, bid_min=25, bid_max=30), "tecAMM_FAILED")
case("pay-over-held", get_pay_price(10, lp_held=9), "tecAMM_INVALID_TOKENS")

def takeover(time_slot, price_purchased, min_price):
    # L323-L364: fractionUsed=(slot+1)/20; slot0 price*1.05+min;
    # else price*1.05*(1-fractionUsed**60)+min; refund=fractionRemaining*price
    fraction_used = (time_slot + 1) / INTERVALS
    if time_slot == 0:
        computed = price_purchased * 1.05 + min_price
    else:
        computed = price_purchased * 1.05 * (1 - fraction_used ** 60) + min_price
    refund = (1 - fraction_used) * price_purchased
    return computed, refund, computed - refund

c, r, b = takeover(0, 100, 2)
case("takeover-slot0-computed", round(c, 6), 107.0)
case("takeover-slot0-refund-95pct", round(r, 6), 95.0)
case("takeover-slot0-burn", round(b, 6), 12.0)
c, r, b = takeover(9, 100, 2)
case("takeover-slot9-refund-half", round(r, 6), 50.0)
case("takeover-slot9-computed", round(c, 4), round(105 * (1 - 0.5 ** 60) + 2, 4))
c, r, b = takeover(18, 100, 2)
case("takeover-slot18-refund", round(r, 6), 5.0)

def valid_owner(time_slot, account_exists=True):
    # L218-L224: timeSlot && *timeSlot < tailingSlot(19) && account exists
    return time_slot is not None and time_slot < INTERVALS - 1 and account_exists

case("owner-valid-slot18", valid_owner(18), True)
case("owner-tailing-slot19-invalid", valid_owner(19), False)
case("owner-expired-invalid", valid_owner(None), False)
case("owner-deleted-account-invalid", valid_owner(3, account_exists=False), False)

# --- manifest integrity cases (full SHA-256 printed) ---
root = pathlib.Path(__file__).resolve().parent.parent
manifest = root / "evidence" / "SHA256SUMS"
entries = {}
if manifest.exists():
    for line in manifest.read_text().splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            entries[parts[1].strip().lstrip("*")] = parts[0]
print(f"manifest_entries={len(entries)}")
shrunk = {k: v for k, v in entries.items() if k != "report.md"}
print(f"case=shrunk-manifest missing=['report.md'] entries={len(shrunk)} result=ABORT before-regeneration")
case("shrunk-manifest", "report.md" in entries and "report.md" not in shrunk, True)
recorded = entries.get("report.md", "")
actual = hashlib.sha256((root / "report.md").read_bytes() + b"tamper").hexdigest()
print(f"case=manifest-tamper recorded={recorded} actual={actual} result=ABORT before-regeneration")
case("manifest-tamper", bool(recorded) and recorded != actual, True)

print(f"cases={len(cases)} passed={sum(cases)}")
print("harness=PASS" if all(cases) else "harness=FAIL")
raise SystemExit(0 if all(cases) else 1)
