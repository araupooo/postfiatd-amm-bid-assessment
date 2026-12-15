# Postfiatd AMM auction-slot bid safety assessment

Pinned upstream: postfiatorg/postfiatd `0085a1ff885d6a446369cf73a4430f75af22be55`. All file:line citations are at this commit, verified in a local checkout of the pinned commit.

Labels: [source-derived] = read directly from pinned source; [modelled] = deterministic harness model of that source, not a live node run; [unsupported] = not established by this pack.

## Source inventory [source-derived]
- `include/xrpl/protocol/AMMCore.h#L34-L41` constants: TOTAL_TIME_SLOT_SECS=86400 (24h), AUCTION_SLOT_TIME_INTERVALS=20, AUCTION_SLOT_MAX_AUTH_ACCOUNTS=4, AUCTION_SLOT_DISCOUNTED_FEE_FRACTION=10, AUCTION_SLOT_MIN_FEE_FRACTION=25, interval = 4320s.
- `src/xrpld/app/tx/detail/AMMBid.cpp#L33-L37` checkExtraFeatures requires ammEnabled (amendment gating).
- `AMMBid.cpp#L40-L93` preflight: invalid asset pair rejected; invalid BidMin/BidMax amounts rejected; more than 4 AuthAccounts temMALFORMED; under fixAMMv1_3, self or duplicate auth account temMALFORMED.
- `AMMBid.cpp#L96-L169` preclaim: missing AMM terNO_AMM; zero LP balance tecAMM_EMPTY; nonexistent auth account terNO_ACCOUNT; bidder holds no LP tokens tecAMM_INVALID_TOKENS; BidMin/BidMax wrong LP issue temBAD_AMM_TOKENS; bid over held LP or >= total LP balance tecAMM_INVALID_TOKENS; BidMin > BidMax tecAMM_INVALID_TOKENS.
- `AMMBid.cpp#L171-L198` applyBid setup: missing AMM in apply tecINTERNAL; auction-slot field handling gated by fixInnerObjTemplate (missing slot under the fix is tecINTERNAL).
- `AMMBid.cpp#L199-L224` pricing inputs: discountedFee = sfTradingFee / 10; minSlotPrice = lptAMMBalance * tradingFee / 25; validOwner requires timeSlot < 19 (tailing slot excluded) and the owner account still exists.
- `AMMBid.cpp#L226-L267` updateSlot: sets owner, expiration = current + 86400, discounted fee (absent when zero), price, auth accounts (absent when not supplied); burns LP via redeemIOU; burn >= LP balance is tecINTERNAL.
- `AMMBid.cpp#L269-L308` getPayPrice: BidMin raises the price paid, BidMax caps it (over cap tecAMM_FAILED), paying more than held LP tecAMM_INVALID_TOKENS.
- `AMMBid.cpp#L310-L367` unowned/expired slot pays minSlotPrice (all burned); takeover price = pricePurchased * 1.05 + minSlotPrice in interval 0, else pricePurchased * 1.05 * (1 - fractionUsed^60) + minSlotPrice; previous owner refunded fractionRemaining * pricePurchased (95% in interval 0); refund over pay price tecINTERNAL; burn = payPrice - refund.
- `AMMBid.cpp#L371-L382` doApply via Sandbox, applied only on success flag.

## Harness cases [modelled]
Deterministic model in `harness/ammbid.py`, unedited output in `evidence/harness.log`, fresh-clone transcript in `evidence/transcript.txt`. Cases cover preflight bounds (pair, amounts, auth count/self/duplicate, pre-fix duplicate), preclaim gates (no AMM, empty, missing auth account, non-LP, wrong issue, over-held, equal-to-balance, min>max), pricing (min slot price, discounted fee flooring, slot/interval duration), pay-price bounds (BidMin raise, BidMax cap, both, over-held), takeover economics (interval 0 / 9 / 18 computed price, refund, burn), owner validity (slot 18, tailing slot 19, expired, deleted account), and manifest guards (shrunk-manifest, manifest-tamper, full SHA-256 digests printed).

Key modelled numbers: LP balance 10000 at 0.5% trading fee gives minSlotPrice 2.0; trading fee 500 gives discounted fee 50; takeover at interval 0 of a 100-unit slot with min price 2 costs 107, refunds 95, burns 12; interval 9 refunds 50; interval 18 refunds 5.

## Findings
1. **HIGH** [modelled] Slot takeover is cheap late and refund-heavy early: the 1.05x premium decays with fractionUsed^60 while the refund is linear in remaining time, so most of an early takeover payment returns to the previous owner and only the remainder burns. Remediation: bidders model refund vs burn per interval before bidding; do not treat pricePurchased as sunk.
2. **MEDIUM** [source-derived] BidMin is a floor the bidder imposes on themselves: getPayPrice pays max(computed, BidMin) even when the slot is unowned and minSlotPrice is lower. Remediation: wallets warn that BidMin overpays on an unowned slot.
3. **MEDIUM** [source-derived] The tailing interval (slot 19) and a deleted owner account both make the slot effectively unowned: no refund is paid and the bidder pays only minSlotPrice. Remediation: slot holders should not expect a refund in the final interval.
4. **LOW** [source-derived] Bounds fail closed: auth accounts capped at 4 with self/duplicate rejection under fixAMMv1_3, bids capped by held LP and strictly below total LP balance, BidMax overage tecAMM_FAILED. Remediation: none.
5. **INFO** [unsupported] Live amendment activation (AMM, fixAMMv1_3, fixInnerObjTemplate), actual pool fees, and auction-slot trade discount realization are not measured here.

## Claim-to-evidence index
- Constants: [source-derived] AMMCore.h#L34-L41; cases slot-duration-secs, interval-secs, preflight-auth-four-ok.
- Amendment gating: [source-derived] AMMBid.cpp#L33-L37, fixAMMv1_3 at L74-L89, fixInnerObjTemplate at L188-L198; case preflight-auth-duplicate-pre-fix.
- Preflight bounds: [source-derived] AMMBid.cpp#L40-L93; cases preflight-valid, preflight-invalid-pair, preflight-bad-bidmin, preflight-auth-too-many, preflight-auth-self, preflight-auth-duplicate.
- Preclaim gates: [source-derived] AMMBid.cpp#L96-L169; cases preclaim-ok, preclaim-no-amm, preclaim-empty, preclaim-auth-missing, preclaim-not-lp, preclaim-bidmin-wrong-issue, preclaim-bidmin-over-held, preclaim-bidmax-eq-balance, preclaim-min-over-max.
- Pricing: [source-derived] AMMBid.cpp#L199-L224; cases min-slot-price, discounted-fee, discounted-fee-floors, discounted-fee-zero.
- Pay-price bounds: [source-derived] AMMBid.cpp#L269-L308; cases pay-no-bounds, pay-bidmin-raises, pay-bidmax-caps-out, pay-both-in-range, pay-both-over-max, pay-over-held.
- Takeover/refund/burn: [source-derived] AMMBid.cpp#L310-L367; cases takeover-slot0-computed, takeover-slot0-refund-95pct, takeover-slot0-burn, takeover-slot9-refund-half, takeover-slot9-computed, takeover-slot18-refund.
- Owner validity / account deletion: [source-derived] AMMBid.cpp#L218-L224; cases owner-valid-slot18, owner-tailing-slot19-invalid, owner-expired-invalid, owner-deleted-account-invalid.
- Resource exhaustion: [modelled] auth-account and interval bounds are constant-size (4 accounts, 20 intervals); cases preflight-auth-too-many, interval-secs.
- Manifest guards: [modelled] cases shrunk-manifest, manifest-tamper, full digests in evidence/harness.log.

## Reproduction
`git clone <repo> && cd <repo> && sha256sum -c evidence/SHA256SUMS && bash run_all.sh; echo exit=$?` — see `evidence/transcript.txt`. CI verifies the committed manifest before regeneration. Exit 0, `harness=PASS`.
