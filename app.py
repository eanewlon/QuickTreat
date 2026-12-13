from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
import os, uvicorn, uuid, qrcode, io

app = FastAPI(title="QuickTreat")
SESSIONS = {}

@app.post("/api/session")
async def save_session(request: Request):
    data = await request.json()
    sid = data.get("id") or uuid.uuid4().hex[:6].upper()
    SESSIONS[sid] = data
    return JSONResponse({"id": sid})

@app.get("/api/session/{sid}")
async def get_session(sid: str):
    if sid not in SESSIONS:
        return JSONResponse({"error": "Not found"}, status_code=404)
    return JSONResponse(SESSIONS[sid])

@app.post("/api/session/{sid}/merge")
async def merge_guest_update(sid: str, request: Request):
    if sid not in SESSIONS:
        return JSONResponse({"error": "Not found"}, status_code=404)
    patch = await request.json()
    session = SESSIONS[sid]

    guest = patch.get("guest")
    if guest:
        existing = next((d for d in session["diners"] if d["id"] == guest["id"]), None)
        if existing:
            keep_honoree = existing.get("honoree", False)
            existing.update(guest)
            existing["honoree"] = keep_honoree
        else:
            session["diners"].append(guest)

    claimed_ids = set(patch.get("claimedItemIds", []))
    gid = guest["id"] if guest else None
    if gid is not None:
        for item in session.get("tableItems", []):
            claimers = [c for c in item.get("claimers", []) if c != gid]
            if item["id"] in claimed_ids:
                claimers.append(gid)
            item["claimers"] = claimers

    for key in ("vols", "winnerId", "splitVols", "reasonTxt"):
        if key in patch:
            session[key] = patch[key]

    return JSONResponse(session)

@app.get("/api/qr")
async def generate_qr(url: str):
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")

@app.get("/manifest.json")
async def pwa_manifest():
    return JSONResponse({
        "name": "QuickTreat — Bill Split & Wallet",
        "short_name": "QuickTreat",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#0f172a",
        "icons": [{"src": "/api/qr?url=QuickTreat", "sizes": "192x192", "type": "image/png"}]
    })

@app.get("/sw.js")
async def service_worker():
    sw_code = """
    const CACHE = 'quicktreat-v10';
    self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(['/', '/manifest.json']))); self.skipWaiting(); });
    self.addEventListener('activate', e => {
      e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
    });
    self.addEventListener('fetch', e => {
      if (e.request.method !== 'GET' || e.request.url.includes('/api/')) return;
      e.respondWith(fetch(e.request).then(r => { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); return r; }).catch(() => caches.match(e.request).then(r => r || caches.match('/'))));
    });
    """
    return Response(content=sw_code, media_type="application/javascript")

HTML_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>QuickTreat</title>
<link rel="manifest" href="/manifest.json" />
<meta name="theme-color" content="#0f172a" />
<meta name="mobile-web-app-capable" content="yes" />
<script src="https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js"></script>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #e5e7eb; color: #0f172a; }
  .app { max-width: 430px; margin: 0 auto; min-height: 100vh; background: #f8fafc; box-shadow: 0 12px 35px rgba(0,0,0,0.12); display: flex; flex-direction: column; }
  .topbar { background: #0f172a; color: #fff; padding: 14px 16px; display: flex; justify-content: space-between; align-items: center; position: sticky; top: 0; z-index: 10; }
  .brand { font-size: 18px; font-weight: 800; }
  .badge-live { font-size: 10px; background: #065f46; color: #6ee7b7; padding: 2px 8px; border-radius: 99px; margin-left: 6px; font-weight: 700; }
  .sub { font-size: 12px; color: #94a3b8; margin-top: 2px; }
  .nav-btns button { border: none; padding: 6px 10px; border-radius: 8px; font-size: 12px; font-weight: 700; cursor: pointer; margin-left: 3px; }
  .nav-active { background: #fff; color: #0f172a; }
  .nav-idle { background: #1e293b; color: #cbd5e1; }
  .content { padding: 14px; display: flex; flex-direction: column; gap: 12px; flex: 1; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 16px; padding: 14px; box-shadow: 0 1px 3px rgba(0,0,0,0.03); }
  .card-amber { background: #fffbeb; border-color: #fde68a; }
  .card-indigo { background: #eef2ff; border-color: #c7d2fe; }
  .card-title { font-size: 13px; font-weight: 800; margin-bottom: 4px; display: flex; justify-content: space-between; align-items: center; }
  .card-desc { font-size: 12px; color: #64748b; margin-bottom: 8px; }
  .btn-row { display: flex; flex-wrap: wrap; gap: 6px; }
  .pill { border: 1px solid #cbd5e1; background: #fff; color: #334155; padding: 6px 11px; border-radius: 10px; font-size: 12px; font-weight: 600; cursor: pointer; }
  .pill-dark { background: #0f172a; color: #fff; border-color: #0f172a; }
  .pill-green { background: #10b981; color: #fff; border-color: #10b981; }
  .pill-amber { background: #d97706; color: #fff; border-color: #d97706; }
  .btn-primary { width: 100%; background: #0f172a; color: #fff; border: none; padding: 13px; border-radius: 12px; font-size: 14px; font-weight: 700; cursor: pointer; }
  .input-sm { width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 12px; }
  .item-chip { display: flex; justify-content: space-between; align-items: center; padding: 9px 11px; border: 1.5px solid #e2e8f0; border-radius: 12px; margin-top: 6px; cursor: pointer; background: #fff; }
  .item-claimed { border-color: #10b981; background: #ecfdf5; }
  .hidden { display: none !important; }
  .modal-bg { position: fixed; inset: 0; background: rgba(15,23,42,0.65); display: flex; align-items: center; justify-content: center; padding: 16px; z-index: 50; }
  .modal { background: #fff; width: 100%; max-width: 390px; border-radius: 20px; padding: 18px; box-shadow: 0 20px 40px rgba(0,0,0,0.25); }
  .modal-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
</style>
</head>

<body>
<!-- FULL-SCREEN GUEST WELCOME GATE (Only visible thing until Guest taps Join) -->
<div id="guest-gate-screen" class="hidden" style="min-height:100vh; background:#0f172a; display:flex; align-items:center; justify-content:center; padding:20px;">
  <div style="background:#fff; width:100%; max-width:390px; border-radius:24px; padding:28px 22px; text-align:center; box-shadow:0 20px 50px rgba(0,0,0,0.4);">
    <div style="font-size:38px; margin-bottom:10px;">👋</div>
    <div style="font-size:20px; font-weight:800; color:#0f172a;">Welcome to the Table!</div>
    <p id="gate-merchant-label" style="font-size:13px; color:#64748b; margin:6px 0 18px;">Enter your name to join the bill split:</p>
    <input type="text" id="gate-name-input" placeholder="Your first name (e.g. Michelle)" class="input-sm" style="font-size:16px; padding:12px 14px; text-align:center; font-weight:700; margin-bottom:12px;" onkeydown="if(event.key==='Enter') submitGuestGate()" />
    <button class="btn-primary" style="background:#10b981; font-size:15px; padding:14px;" onclick="submitGuestGate()">Join Table →</button>
    <div id="gate-existing-box" class="hidden" style="margin-top:16px; padding-top:14px; border-top:1px solid #e2e8f0;">
      <div style="font-size:11px; font-weight:700; color:#64748b; margin-bottom:8px;">Or tap your name if already added:</div>
      <div id="gate-existing-pills" class="btn-row" style="justify-content:center;"></div>
    </div>
  </div>
</div>
<div class="app" id="main-app-shell">
  <div class="topbar">
    <div>
      <div><span class="brand">QuickTreat</span><span id="role-badge" class="badge-live">Host Mode</span></div>
      <div class="sub" id="merchant-sub">Ready to Scan Receipt</div>
    </div>
    <div class="nav-btns" id="host-nav">
      <button class="pill-green" onclick="onclick="document.getElementById('scan-modal').classList.remove('hidden')"">📸 Scan</button>
      <button style="background:#4f46e5; color:#fff;" onclick="openQRShare()">📲 QR</button>
      <button id="tab-split" class="nav-active" onclick="switchTab('split')">Split</button>
      <button id="tab-wallet" class="nav-idle" onclick="switchTab('wallet')">Wallet</button>
    </div>
  </div>

  <div id="view-split" class="content">
    <div id="guest-panel" class="card card-indigo hidden">
      <div class="card-title" style="color:#3730a3;"><span>👋 Welcome to the Table!</span><span id="guest-due-badge" style="font-size:15px;">$0.00</span></div>
      <div class="card-desc" style="color:#4338ca;">Select your name (or add yourself) and tap the items you ordered:</div>
      <div style="display:flex; gap:6px; margin-bottom:8px;">
        <select id="guest-select" onchange="selectGuestIdentity(this.value)" class="input-sm">
        </select>
        <input type="text" id="guest-new-name" placeholder="Or type your name..." class="input-sm" />
        <button class="pill pill-dark" onclick="joinAsNewGuest()">Join</button>
      </div>
      <div style="border-top:1px solid #c7d2fe; padding-top:8px; margin-top:4px;">
        <div style="font-size:11px; font-weight:800; color:#3730a3; margin-bottom:6px;">1️⃣ CONFIRM YOUR ITEMS:</div>
        <button id="guest-confirm-btn" class="btn-primary" style="background:#10b981; padding:10px; margin-bottom:10px;" onclick="toggleGuestConfirmed()">
          ✅ Confirm My Items
        </button>

        <div style="font-size:11px; font-weight:800; color:#3730a3; margin-bottom:6px;">2️⃣ SELECT & APPROVE PAYMENT METHOD:</div>
        <div class="btn-row">
          <button id="gpay-wallet" class="pill" onclick="selectGuestPayChoice('Digital Wallet')">📱 Phone Wallet</button>
          <button id="gpay-cash" class="pill" onclick="selectGuestPayChoice('Cash')">💵 Cash</button>
          <button id="gpay-iou" class="pill" onclick="selectGuestPayChoice('IOU')">🤝 IOU</button>
        </div>

        <div id="guest-cash-box" class="hidden" style="margin-top:8px; background:#ecfdf5; padding:8px; border-radius:8px; font-size:12px; color:#065f46; font-weight:700;">
          Handing Host ($): <input type="number" id="guest-cash-in" value="20" oninput="updateGuestCash(this.value)" style="width:65px; padding:3px 6px; border-radius:6px; border:1px solid #a7f3d0;" />
          <span id="guest-change-out" style="margin-left:8px;">Change: $0.00</span>
        </div>

        <button id="guest-pay-approve-btn" class="btn-primary" style="background:#4f46e5; margin-top:8px; padding:10px;" onclick="toggleGuestPayApproved()">
          🔒 Approve Payment Method
        </button>

        <div id="detected-wallets" class="btn-row hidden" style="margin-top:10px;"></div>
      </div>
      <button id="guest-confirm-btn" class="btn-primary" style="background:#10b981; margin-top:10px; padding:11px;" onclick="toggleGuestConfirmed()">
        ✅ Confirm My Items
      </button>
    </div>

    <div id="host-empty-card" class="card" style="text-align:center; padding:22px 14px;">
      <div style="font-size:28px; margin-bottom:6px;">🧾</div>
      <div style="font-size:15px; font-weight:800;">Start a New Bill Split</div>
      <p style="font-size:12px; color:#64748b; margin:4px 0 12px;">Snap any restaurant or store receipt, or add items manually.</p>
      <button class="btn-primary" style="background:#10b981;" onclick="document.getElementById('scan-modal').classList.remove('hidden')"">📸 Scan Receipt Camera</button>
    </div>

    <div id="items-card" class="card hidden">
      <div class="card-title">
        <span>📋 Receipt Items (Tap to Claim)</span>
        <span id="active-claimer-label" style="font-size:11px; color:#10b981;">Claiming as: You (Host)</span>
      </div>
      <div class="card-desc">Tap an item to claim it (tap again to share or unclaim):</div>
      <div id="active-person-pills" class="btn-row" style="margin-bottom:8px;"></div>
      <div id="master-items-list"></div>
      <div id="host-add-item-row" style="display:flex; gap:6px; margin-top:10px; padding-top:10px; border-top:1px solid #f1f5f9;">
        <input type="text" id="quick-item-name" class="input-sm" placeholder="Add item..." style="flex:2;" />
        <input type="number" id="quick-item-price" class="input-sm" placeholder="$0.00" step="0.01" style="flex:1;" />
        <button class="pill pill-dark" onclick="quickAddItem()">+ Add</button>
      </div>
    </div>

    <div id="celebration-card" class="card card-amber hidden">
      <div class="card-title" style="color:#92400e;"><span>🎉 Celebrating Someone? (Free)</span><span id="occ-label">None</span></div>
      <div class="btn-row">
        <button class="pill" onclick="setOccasion('None')">None</button>
        <button class="pill" onclick="setOccasion('🎂 Birthday')">🎂 B-Day</button>
        <button class="pill" onclick="setOccasion('🥂 Anniversary')">🥂 Anniv.</button>
        <button class="pill" onclick="setOccasion('🏡 Welcome Home')">🏡 Welcome</button>
      </div>
      <div id="honoree-box" class="hidden" style="margin-top:8px; padding-top:8px; border-top:1px solid #fde68a;">
        <div id="honoree-pills" class="btn-row"></div>
      </div>
    </div>

    <div id="cover-card" class="card hidden">
      <div class="card-title"><span>👑 Cover the Whole Bill</span></div>
      <div class="card-desc">Tap anyone volunteering to pick up the entire check:</div>
      <div id="cover-buttons" class="btn-row"></div>
      <div id="cover-status" class="hidden" style="margin-top:8px; padding:8px; border-radius:8px; background:#ecfdf5; color:#065f46; font-size:12px; font-weight:700;"></div>
    </div>

<!-- TAX & TIP SETTINGS (Host Only) -->
    <div id="tax-card" class="card hidden">
      <div class="card-title"><span>🧮 Tax & Tip Settings</span><span id="tax-tip-summary" style="color:#4f46e5;">8.73% Tax • 20% Tip</span></div>
      <div style="display:flex; gap:8px; margin-top:6px;">
        <div style="flex:1;"><label style="font-size:10px; font-weight:800; color:#64748b;">TAX %</label><input type="number" id="tax-input" value="8.725" step="0.1" oninput="updateRates()" class="input-sm" /></div>
        <div style="flex:1;"><label style="font-size:10px; font-weight:800; color:#64748b;">TIP %</label><input type="number" id="tip-input" value="20" step="1" oninput="updateRates()" class="input-sm" /></div>
      </div>
      <div class="btn-row" style="margin-top:8px;">
        <button class="pill" onclick="setTipPreset(0)">🛒 Retail (0% Tip)</button>
        <button class="pill" onclick="setTipPreset(15)">15%</button>
        <button class="pill" onclick="setTipPreset(18)">18%</button>
        <button class="pill" onclick="setTipPreset(20)">20%</button>
        <button class="pill" onclick="setTipPreset(25)">25%</button>
      </div>
    </div>

    <!-- TABLE SUMMARY & PEOPLE -->
    <div id="summary-section" class="hidden" style="display:flex; flex-direction:column; gap:10px;">
      <div style="display:flex; justify-content:space-between; align-items:center; font-size:12px; font-weight:800; color:#475569;">
        <span>WHO OWES WHAT</span>
        <div style="display:flex; align-items:center; gap:8px;">
          <button id="add-person-btn" class="pill pill-dark" style="padding:4px 9px; font-size:11px;" onclick="addDiner()">+ Add Person</button>
          <span id="grand-total" style="color:#0f172a;">Total: $0.00</span>
        </div>
      </div>
      <div id="diners-list" style="display:flex; flex-direction:column; gap:8px;"></div>
      <button id="save-wallet-btn" class="btn-primary" onclick="saveToWallet()">💾 Save Receipt to Phone Wallet</button>
    </div>

    <!-- GUEST VIRAL DOWNLOAD FOOTER -->
    <div id="viral-footer" style="background:linear-gradient(135deg,#4f46e5,#2563eb); color:#fff; border-radius:16px; padding:14px; display:flex; justify-content:space-between; align-items:center;">
      <div>
        <div style="font-size:13px; font-weight:800;">Splitting a check later?</div>
        <div style="font-size:11px; opacity:0.9;">Get QuickTreat — free, works offline.</div>
      </div>
      <button style="background:#fff; color:#3730a3; border:none; padding:8px 14px; border-radius:10px; font-size:12px; font-weight:800; cursor:pointer;" onclick="installQuickTreat()">Get App</button>
    </div>
  </div>

  <!-- TAB 2: RECEIPT WALLET (Host Only) -->
  <div id="view-wallet" class="content hidden">
    <div style="display:flex; justify-content:space-between; align-items:center;">
      <div><div style="font-size:16px; font-weight:800;">Local Receipt Wallet</div><div style="font-size:12px; color:#64748b;">Stored privately on your phone</div></div>
      <span id="wallet-count" class="pill" style="background:#f1f5f9;">0 Saved</span>
    </div>
    <div id="wallet-list" style="display:flex; flex-direction:column; gap:10px;"></div>
  </div>
</div>

<!-- MODALS -->
<div id="scan-modal" class="modal-bg hidden"><div class="modal"><div style="display:flex; justify-content:space-between;"><span style="font-size:11px; font-weight:800; color:#065f46; background:#d1fae5; padding:3px 9px; border-radius:99px;">📸 OFFLINE RECEIPT OCR</span><button onclick="document.getElementById('scan-modal').classList.add('hidden')" style="border:none; background:none; font-size:18px; cursor:pointer;">✕</button></div><input type="file" id="receipt-file" accept="image/*" capture="environment" class="hidden" onchange="processReceiptImage(event)" /><button class="btn-primary" style="margin-top:12px; background:#10b981;" onclick="document.getElementById('receipt-file').click()">📷 Snap Receipt Photo</button><div id="ocr-progress" class="hidden" style="margin-top:10px; padding:10px; background:#f1f5f9; border-radius:10px; font-size:12px; font-weight:700; text-align:center;"></div><div id="scanned-editor" class="hidden" style="margin-top:10px;"><input type="text" id="scan-merchant" class="input-sm" placeholder="Store / Restaurant Name" style="margin-bottom:8px; font-weight:700;" /><div id="scanned-items-box" style="max-height:170px; overflow-y:auto;"></div><div style="display:flex; gap:6px; margin-top:8px;"><input type="text" id="add-item-name" class="input-sm" placeholder="Item name (optional)" style="flex:2;" /><input type="number" id="add-item-price" class="input-sm" placeholder="$0.00" step="0.01" style="flex:1;" /><button class="pill pill-dark" onclick="addManualScanItem()">+</button></div><details style="margin-top:8px; font-size:11px;"><summary style="cursor:pointer; font-weight:700;">🔍 Raw Scanned Text</summary><pre id="raw-ocr-debug" style="white-space:pre-wrap; background:#f1f5f9; padding:6px; border-radius:6px; max-height:90px; overflow-y:auto;"></pre></details><button class="btn-primary" style="margin-top:10px;" onclick="applyScannedReceipt()">✓ Load Items to Table</button></div></div></div>
<div id="qr-modal" class="modal-bg hidden"><div class="modal" style="text-align:center;"><div style="display:flex; justify-content:space-between;"><span id="qr-mode-badge" style="font-size:11px; font-weight:800; color:#3730a3; background:#eef2ff; padding:3px 9px; border-radius:99px;">📲 GUEST QR LINK</span><button onclick="document.getElementById('qr-modal').classList.add('hidden')" style="border:none; background:none; font-size:18px; cursor:pointer;">✕</button></div><div style="font-size:15px; font-weight:800; margin-top:8px;">Friends Scan to Claim Their Items</div><div id="qrcode-box" style="display:flex; justify-content:center; margin:14px auto; padding:10px; border:1px solid #e2e8f0; border-radius:14px; width:fit-content;"></div><input type="text" id="qr-share-url" readonly class="input-sm" style="text-align:center; font-size:11px; margin-bottom:8px;" /><button class="btn-primary" onclick="copyShareLink()">📋 Copy Guest Link</button></div></div>
<div id="cf-modal" class="modal-bg hidden"><div class="modal"><div style="display:flex; justify-content:space-between;"><span style="font-size:11px; font-weight:800; color:#e11d48; background:#ffe4e6; padding:3px 9px; border-radius:99px;">⚔️ CHECK-FIGHT!</span><button onclick="document.getElementById('cf-modal').classList.add('hidden')" style="border:none; background:none; font-size:18px; cursor:pointer;">✕</button></div><div id="cf-title" style="font-size:15px; font-weight:800; margin-top:6px;"></div><div id="cf-reasons" style="max-height:210px; overflow-y:auto; margin-top:6px;"></div><div class="modal-actions"><button id="cf-split-btn" class="pill" style="padding:10px; font-weight:800;" onclick="resolveSplit()">🤝 Split</button><button id="cf-rand-btn" class="pill pill-dark" style="padding:10px; font-weight:800; background:#4f46e5;" onclick="resolveRandom()">🎲 Coin Flip</button></div><div id="cf-anim" class="hidden" style="margin-top:8px; text-align:center; padding:8px; background:#eef2ff; color:#3730a3; border-radius:8px; font-weight:800;"></div></div></div>
<div id="del-modal" class="modal-bg hidden"><div class="modal"><div style="font-size:15px; font-weight:800; color:#b45309;">⚠️ Delete Receipt Permanently?</div><p style="font-size:12px; color:#475569; margin-top:6px;">Keep it if you need proof against double charges, tax write-offs, or pending IOUs.</p><div class="modal-actions"><button class="pill pill-dark" style="padding:10px;" onclick="document.getElementById('del-modal').classList.add('hidden')">Keep Receipt</button><button class="pill" style="padding:10px; background:#e11d48; color:#fff; border-color:#e11d48;" onclick="confirmDel()">Yes, Delete</button></div></div></div>
<!-- CELEBRATION SURPRISE POPUP (Triggers on Honoree's Phone!) -->
<div id="treat-surprise-modal" class="modal-bg hidden" style="z-index:60;">
  <div class="modal" style="text-align:center; background:linear-gradient(135deg,#fffbeb,#fef3c7); border:2px solid #f59e0b;">
    <div id="treat-emoji" style="font-size:52px; margin-bottom:6px;">🎉</div>
    <div id="treat-headline" style="font-size:20px; font-weight:900; color:#92400e;">Happy Celebration!</div>
    <p id="treat-subtext" style="font-size:13px; color:#b45309; margin-top:4px;">The table is covering your meal tonight!</p>
    <div style="margin:18px 0; padding:14px; background:#fff; border-radius:16px; border:1px solid #fde68a;">
      <div style="font-size:11px; font-weight:800; color:#64748b; text-transform:uppercase;">Your Total</div>
      <div id="treat-countdown-num" style="font-size:36px; font-weight:900; color:#10b981; margin-top:2px;">$0.00</div>
    </div>
    <button class="btn-primary" style="background:#d97706;" onclick="document.getElementById('treat-surprise-modal').classList.add('hidden')">🙌 Awesome, Thank You!</button>
  </div>
</div>

<script>
const isGuest = new URLSearchParams(window.location.search).get("g") === "1";
let merchantName = "New Receipt", taxRate = 0.08725, tipRate = 0.20;
let diners = [{ id: 1, name: "You (Host)", honoree: false, pay: "Card", cash: 0 }];
let activeDinerId = 1;
let tableItems = [];
let occasion = "None", vols = [], winnerId = null, splitVols = false, reasonTxt = "", delId = null;
let wallet = JSON.parse(localStorage.getItem('qt_wallet') || '[]');
const reasons = ["💼 Company reimbursement", "🧾 Tax write-off", "💳 Credit card points", "🎂 My celebration treat", "🤝 You got it last time"];
let scannedItems = [], lastReceiptPhoto = null, currentSessionId = null;
let wasHonoree = false;

function persistWallet() { try { localStorage.setItem('qt_wallet', JSON.stringify(wallet)); } catch (e) {} }
function openScanner() { document.getElementById('scan-modal').classList.remove('hidden'); }
function switchTab(t) {
  document.getElementById('view-split').classList.toggle('hidden', t !== 'split');
  document.getElementById('view-wallet').classList.toggle('hidden', t !== 'wallet');
  document.getElementById('tab-split').className = t === 'split' ? 'nav-active' : 'nav-idle';
  document.getElementById('tab-wallet').className = t === 'wallet' ? 'nav-active' : 'nav-idle';
  if (t === 'wallet') renderWallet();
}

function applyRoleUI() {
  if (isGuest) {
    activeDinerId = null;
    // Hide the entire app shell so ONLY the Welcome Gate window is visible
    document.getElementById('main-app-shell').classList.add('hidden');
    document.getElementById('guest-gate-screen').classList.remove('hidden');

    document.getElementById('role-badge').textContent = "Guest View";
    document.getElementById('host-nav').classList.add('hidden');
    document.getElementById('host-empty-card').classList.add('hidden');
    document.getElementById('host-add-item-row').classList.add('hidden');
    document.getElementById('tax-card').classList.add('hidden');
    document.getElementById('add-person-btn').classList.add('hidden');
    document.getElementById('save-wallet-btn').classList.add('hidden');
    document.getElementById('guest-panel').classList.remove('hidden');

    document.getElementById('gate-merchant-label').textContent = `Splitting ${merchantName} — enter your name to claim your items:`;
    const otherDiners = diners.filter(d => d.id !== 1);
    if (otherDiners.length > 0) {
      document.getElementById('gate-existing-box').classList.remove('hidden');
      const pills = document.getElementById('gate-existing-pills');
      pills.innerHTML = "";
      otherDiners.forEach(d => {
        const b = document.createElement('button');
        b.className = "pill";
        b.textContent = d.name;
        b.onclick = () => {
          activeDinerId = d.id;
          revealGuestApp();
        };
        pills.appendChild(b);
      });
    }
    setTimeout(() => document.getElementById('gate-name-input').focus(), 100);
  }
}

function joinAsNewGuest() {
  const inp = document.getElementById('guest-new-name');
  const name = inp.value.trim();
  if (!name) return;
  const newId = Date.now();
  diners.push({ id: newId, name, honoree: false, pay: "Venmo", cash: 0 });
  activeDinerId = newId;
  inp.value = "";
  syncToServerIfLive(); render();
}
function submitGuestGate() {
  const inp = document.getElementById('gate-name-input');
  const name = inp.value.trim();
  if (!name) { inp.focus(); return; }

  const existing = diners.find(d => d.name.toLowerCase() === name.toLowerCase() && d.id !== 1);
  if (existing) {
    activeDinerId = existing.id;
  } else {
    const newId = Date.now();
    diners.push({ id: newId, name, honoree: false, pay: "Venmo", cash: 0 });
    activeDinerId = newId;
  }

  syncToServerIfLive();
  revealGuestApp();
}

function revealGuestApp() {
  document.getElementById('guest-gate-screen').classList.add('hidden');
  document.getElementById('main-app-shell').classList.remove('hidden');
  render();
}

function selectGuestIdentity(id) { activeDinerId = parseInt(id); render(); }

function scanPhoneWallets() {
  const box = document.getElementById('detected-wallets');
  box.classList.remove('hidden');
  const ua = navigator.userAgent || "";
  const due = document.getElementById('guest-due-badge').textContent.replace('$', '');
  let btns = [];
  if (/iPhone|iPad|iPod/i.test(ua)) btns.push(`<a href="sms:&body=Sending%20$${due}%20for%20${encodeURIComponent(merchantName)}" class="pill pill-dark" style="text-decoration:none;">🍎 Apple Cash</a>`);
  if (/Android/i.test(ua)) btns.push(`<a href="https://google.com" target="_blank" class="pill pill-dark" style="text-decoration:none;">🤖 Google Wallet</a>`);
  btns.push(`<a href="venmo://paycharge?txn=pay&amount=${due}&note=${encodeURIComponent(merchantName)}" class="pill" style="text-decoration:none;">💙 Venmo</a>`);
  btns.push(`<a href="https://cash.app" target="_blank" class="pill" style="text-decoration:none;">💚 Cash App</a>`);
  btns.push(`<a href="https://paypal.com" target="_blank" class="pill" style="text-decoration:none;">🅿️ PayPal</a>`);
  box.innerHTML = btns.join("");
  setGuestPay("Digital Wallet");
}

function setGuestPay(method) {
  const me = diners.find(d => d.id === activeDinerId);
  if (me) me.pay = method;
  document.getElementById('guest-cash-box').classList.toggle('hidden', method !== 'Cash');
  syncToServerIfLive(); render();
}

function updateGuestCash(val) {
  const me = diners.find(d => d.id === activeDinerId);
  if (me) me.cash = parseFloat(val) || 0;
  syncToServerIfLive(); render();
}

function toggleGuestConfirmed() {
  const me = diners.find(d => d.id === activeDinerId);
  if (!me) return;
  me.confirmed = !me.confirmed;
  syncToServerIfLive();
  render();
}

function toggleItemClaim(itemId) {
  if (isGuest && !activeDinerId) {
    document.getElementById('guest-new-name')?.focus();
    return alert("Enter your name first so we know whose items these are!");
  }
  const item = tableItems.find(i => i.id === itemId);
  if (!item) return;

  // If the guest already confirmed, unlock their confirmation when they change items
  const me = diners.find(d => d.id === activeDinerId);
  if (me) me.confirmed = false;

  item.claimers = item.claimers.includes(activeDinerId)
    ? item.claimers.filter(id => id !== activeDinerId)
    : [...item.claimers, activeDinerId];
  syncToServerIfLive();
  render();
}

function quickAddItem() {
  const n = document.getElementById('quick-item-name').value.trim();
  const p = parseFloat(document.getElementById('quick-item-price').value);
  if (!n || isNaN(p) || p <= 0) return;
  tableItems.push({ id: Date.now() + Math.random(), n, p, claimers: [] });
  document.getElementById('quick-item-name').value = "";
  document.getElementById('quick-item-price').value = "";
  render();
}

function addDiner() {
  const newId = Date.now();
  diners.push({ id: newId, name: `Person ${diners.length + 1}`, honoree: false, pay: "Venmo", cash: 0 });
  activeDinerId = newId; render();
}

function renameDiner(id, val) {
  const d = diners.find(x => x.id === id);
  if (d && val.trim()) { d.name = val.trim(); render(); }
}

function updateRates() {
  taxRate = (parseFloat(document.getElementById('tax-input').value) || 0) / 100;
  tipRate = (parseFloat(document.getElementById('tip-input').value) || 0) / 100;
  document.getElementById('tax-tip-summary').textContent = `${(taxRate * 100).toFixed(2).replace(/\.00$/, '')}% Tax • ${(tipRate * 100).toFixed(0)}% Tip`;
  render();
}
function setTipPreset(pct) { document.getElementById('tip-input').value = pct; updateRates(); }
function setOccasion(o) {
  occasion = o;
  document.getElementById('occ-label').textContent = o;
  document.getElementById('honoree-box').classList.toggle('hidden', o === 'None');
  if (o === 'None') diners.forEach(d => d.honoree = false);
  syncToServerIfLive();
  render();
}

function toggleHonoree(id) {
  const d = diners.find(x => x.id === id);
  if (!d.honoree && diners.filter(x => x.honoree).length >= 2) return alert("Free Celebration Mode covers up to 2 people!");
  d.honoree = !d.honoree;
  syncToServerIfLive();
  render();
}
function toggleVol(id) {
  splitVols = false; reasonTxt = "";
  if (vols.includes(id)) { vols = vols.filter(v => v !== id); winnerId = vols.length === 1 ? vols[0] : null; }
  else { vols.push(id); if (vols.length === 1) winnerId = id; else { winnerId = null; openCF(); } }
  syncToServerIfLive(); render();
}

function openCF() {
  const c = vols.length;
  document.getElementById('cf-title').textContent = `${c}-Way Check-Fight!`;
  document.getElementById('cf-anim').classList.add('hidden');
  document.getElementById('cf-split-btn').textContent = c === 2 ? "🤝 Split 50/50" : `🤝 Split ${c} Ways`;
  document.getElementById('cf-rand-btn').textContent = c === 2 ? "🎲 Coin Flip" : `🎡 Random Draw (${c})`;
  const box = document.getElementById('cf-reasons'); box.innerHTML = "";
  vols.forEach(vId => {
    const p = diners.find(d => d.id === vId), div = document.createElement('div'); div.style = "background:#f8fafc; padding:8px; border-radius:10px; margin-top:6px;";
    div.innerHTML = `<div style="font-size:12px; font-weight:800;">${p.name}:</div>`;
    reasons.forEach(r => { const b = document.createElement('button'); b.className = "pill"; b.style = "font-size:11px; padding:4px 7px; margin:3px 3px 0 0;"; b.textContent = r; b.onclick = () => { winnerId = vId; splitVols = false; reasonTxt = r; document.getElementById('cf-modal').classList.add('hidden'); syncToServerIfLive(); render(); }; div.appendChild(b); });
    box.appendChild(div);
  });
  document.getElementById('cf-modal').classList.remove('hidden');
}
function resolveSplit() { splitVols = true; winnerId = null; reasonTxt = `Split ${vols.length} ways`; document.getElementById('cf-modal').classList.add('hidden'); syncToServerIfLive(); render(); }
function resolveRandom() {
  const anim = document.getElementById('cf-anim'); anim.classList.remove('hidden'); let t = 0;
  const iv = setInterval(() => { anim.textContent = `🎯 ${diners.find(d => d.id === vols[t % vols.length]).name}`; if (++t > 10) { clearInterval(iv); winnerId = vols[Math.floor(Math.random() * vols.length)]; splitVols = false; reasonTxt = "Won Tie-Breaker!"; document.getElementById('cf-modal').classList.add('hidden'); syncToServerIfLive(); render(); } }, 85);
}
async function processReceiptImage(e) {
  const file = e.target.files[0]; if (!file) return;
  const prog = document.getElementById('ocr-progress'); prog.classList.remove('hidden'); prog.textContent = "⏳ Reading receipt offline...";
  try {
    const safeImg = await prepareMobileReceipt(file);
    const worker = await Tesseract.createWorker('eng', 1, { logger: m => { if (m.status === 'recognizing text') prog.textContent = `⏳ Reading... ${Math.round(m.progress * 100)}%`; } });
    const { data: { text } } = await worker.recognize(safeImg); await worker.terminate();
    parseReceiptText(text); prog.classList.add('hidden'); document.getElementById('scanned-editor').classList.remove('hidden');
  } catch (err) { prog.textContent = "⚠️ Enter items below:"; document.getElementById('scanned-editor').classList.remove('hidden'); }
}

function prepareMobileReceipt(file) {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => {
      const img = new Image();
      img.onload = () => {
        const scale = img.width > 1200 ? 1200 / img.width : 1, c = document.createElement('canvas');
        c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
        const ctx = c.getContext('2d'); ctx.drawImage(img, 0, 0, c.width, c.height);
        const dUrl = c.toDataURL('image/jpeg', 0.82); lastReceiptPhoto = dUrl; res(dUrl);
      };
      img.onerror = rej; img.src = r.result;
    };
    r.readAsDataURL(file);
  });
}

function parseReceiptText(raw) {
  const dbg = document.getElementById('raw-ocr-debug');
  if (dbg) dbg.textContent = raw;
  const lines = raw.split('\n').map(l => l.trim()).filter(Boolean);
  const rawStore = lines.slice(0, 3).find(l => /[a-zA-Z]{3,}/.test(l)) || "Scanned Receipt";
  document.getElementById('scan-merchant').value = rawStore.replace(/[^\x20-\x7E]/g, '').trim() || "Scanned Receipt";

  scannedItems = [];
  const stop = /\b(subtotal|sub total|amount due|total due|grand total|total)\b/i;
  for (let i = 0; i < lines.length; i++) {
    if (stop.test(lines[i])) break;
    const norm = lines[i].replace(/(\d{1,4})[.,\s](\d{2})(?=\s*[a-zA-Z]{0,3}$)/g, '$1.$2');
    const m = norm.match(/^(.+?)\s+\$?(\d{1,4}\.\d{2})/);
    if (m && /[a-zA-Z]{2,}/.test(m[1])) {
      const cleanName = m[1].replace(/^\d+\s+/, '').replace(/[^\x20-\x7E]/g, '').trim();
      scannedItems.push({ n: cleanName, p: parseFloat(m[2]) });
    }
  }
  if (!scannedItems.length) scannedItems.push({ n: "Item 1", p: 0.00 });
  renderScannedEditor();
}

function renderScannedEditor() {
  const b = document.getElementById('scanned-items-box');
  b.innerHTML = "";
  scannedItems.forEach((it, idx) => {
    const row = document.createElement('div');
    row.style = "display:flex; gap:6px; margin-top:6px;";
    row.innerHTML = `
      <input type="text" value="${it.n}" onchange="scannedItems[${idx}].n=this.value" class="input-sm" style="flex:2;" />
      <input type="number" step="0.01" value="${it.p.toFixed(2)}" onchange="scannedItems[${idx}].p=parseFloat(this.value)||0" class="input-sm" style="width:72px;" />
      <button onclick="scannedItems.splice(${idx},1);renderScannedEditor();" style="border:none;background:none;color:#e11d48;font-weight:800;">✕</button>
    `;
    b.appendChild(row);
  });
}

function addManualScanItem() {
  const n = document.getElementById('add-item-name').value.trim() || `Item #${scannedItems.length + 1}`;
  const p = parseFloat(document.getElementById('add-item-price').value);
  if (isNaN(p) || p <= 0) return;
  scannedItems.push({ n, p });
  document.getElementById('add-item-name').value = "";
  document.getElementById('add-item-price').value = "";
  renderScannedEditor();
}

function applyScannedReceipt() {
  merchantName = (document.getElementById('scan-merchant').value || "Receipt").replace(/[^\x20-\x7E]/g, '').trim();
  document.getElementById('merchant-sub').textContent = merchantName;
  tableItems = scannedItems.map((it, idx) => ({
    id: Date.now() + idx,
    n: it.n,
    p: Number(it.p) || 0,
    claimers: []
  }));
  if (/(mcdonald|wendy|burger king|taco bell|bomgaars|walmart|target|lowes|home depot|grocery)/i.test(merchantName)) {
    setTipPreset(0);
  }
  document.getElementById('scan-modal').classList.add('hidden');
  syncToServerIfLive();
  render();
}

function displayName(d) {
  if (!d) return "";
  if (d.id === 1 && isGuest) {
    return d.name === "You (Host)" ? "Host" : `${d.name} (Host)`;
  }
  return d.name;
}

function triggerTreatSurprise(occ, startAmount) {
  const modal = document.getElementById('treat-surprise-modal');
  const numEl = document.getElementById('treat-countdown-num');
  const parts = occ.split(' ');
  document.getElementById('treat-emoji').textContent = parts[0] || "🎉";
  document.getElementById('treat-headline').textContent = `Happy ${parts.slice(1).join(' ') || 'Celebration'}!`;
  document.getElementById('treat-subtext').textContent = "Your meal is on the table tonight — enjoy!";
  modal.classList.remove('hidden');

  let current = startAmount > 0 ? startAmount : 25.00;
  const step = current / 18;
  numEl.style.color = "#0f172a";
  numEl.textContent = `$${current.toFixed(2)}`;

  const timer = setInterval(() => {
    current -= step;
    if (current <= 0.05) {
      clearInterval(timer);
      numEl.textContent = "$0.00!";
      numEl.style.color = "#10b981";
    } else {
      numEl.textContent = `$${current.toFixed(2)}`;
    }
  }, 45);
}

function render() {
  const hasItems = tableItems.length > 0;
  if (!isGuest) document.getElementById('host-empty-card').classList.toggle('hidden', hasItems);
  ['items-card', 'celebration-card', 'cover-card', 'summary-section'].forEach(id => document.getElementById(id).classList.toggle('hidden', !hasItems));
  if (!isGuest) document.getElementById('tax-card').classList.toggle('hidden', !hasItems);

  const activePerson = isGuest
    ? diners.find(d => d.id === activeDinerId)
    : (diners.find(d => d.id === activeDinerId) || diners[0]);
  if (!isGuest && activePerson) activeDinerId = activePerson.id;
  document.getElementById('active-claimer-label').textContent = activePerson
    ? `Claiming as: ${displayName(activePerson)}`
    : "Enter your name first";

  const gSel = document.getElementById('guest-select');
  if (gSel) gSel.innerHTML = diners.filter(d => d.id !== 1).map(d => `<option value="${d.id}" ${d.id === activeDinerId ? 'selected' : ''}>${displayName(d)}</option>`).join("");
  const pPills = document.getElementById('active-person-pills'); pPills.innerHTML = "";
  if (!isGuest) diners.forEach(d => { const b = document.createElement('button'); b.className = `pill ${d.id === activeDinerId ? 'pill-green' : ''}`; b.textContent = displayName(d); b.onclick = () => { activeDinerId = d.id; render(); }; pPills.appendChild(b); });

  const mList = document.getElementById('master-items-list'); mList.innerHTML = "";
  tableItems.forEach(it => {
    const mine = it.claimers.includes(activeDinerId);
    const names = it.claimers.map(cid => {
      const p = diners.find(d => d.id === cid);
      return p ? (p.confirmed ? `✅ ${displayName(p)}` : displayName(p)) : "";
    }).filter(Boolean);
    const div = document.createElement('div'); div.className = `item-chip ${mine ? 'item-claimed' : ''}`;
    div.onclick = () => toggleItemClaim(it.id);
    div.innerHTML = `<div><div style="font-size:13px; font-weight:700;">${mine ? '✅ ' : '⬜ '}${it.n}</div><div style="font-size:11px; color:#64748b;">${names.length ? 'Claimed by: ' + names.join(', ') : 'Unclaimed — tap to select'}</div></div><div style="font-weight:800; font-size:14px;">$${it.p.toFixed(2)}</div>`;
    mList.appendChild(div);
  });

  let subMap = {}; diners.forEach(d => subMap[d.id] = 0);
  tableItems.forEach(it => { if (it.claimers.length > 0) { const s = it.p / it.claimers.length; it.claimers.forEach(cid => { if (subMap[cid] !== undefined) subMap[cid] += s; }); } });
  const mult = 1 + taxRate + tipRate;
  const grand = tableItems.reduce((a, it) => a + it.p, 0) * mult;
  document.getElementById('grand-total').textContent = `Total: $${grand.toFixed(2)}`;

  let due = {}; diners.forEach(d => due[d.id] = subMap[d.id] * mult);
  if (winnerId !== null) { diners.forEach(d => due[d.id] = 0); due[winnerId] = grand; }
  else if (splitVols && vols.length) { diners.forEach(d => due[d.id] = 0); vols.forEach(v => due[v] = grand / vols.length); }
  else {
    const freeTot = diners.filter(d => d.honoree).reduce((a, d) => a + due[d.id], 0);
    const payers = diners.filter(d => !d.honoree);
    payers.forEach(p => due[p.id] += (payers.length ? freeTot / payers.length : 0));
    diners.filter(d => d.honoree).forEach(h => due[h.id] = 0);
  }

  if (isGuest && activePerson) {
    const cBtn = document.getElementById('guest-confirm-btn');
    if (cBtn) {
      cBtn.textContent = activePerson.confirmed ? "✅ Confirmed! (Tap to Edit)" : "✅ Confirm My Items";
      cBtn.style.background = activePerson.confirmed ? "#059669" : "#10b981";
    }
    const myDue = due[activePerson.id] || 0;
    document.getElementById('guest-due-badge').textContent = `$${myDue.toFixed(2)}`;
    document.getElementById('guest-change-out').textContent = `Change: $${Math.max(0, (activePerson.cash || 0) - myDue).toFixed(2)}`;
    // Trigger Celebration Popup + Rapid Countdown to $0.00 when marked as honoree!
    if (activePerson.honoree && occasion !== "None" && !wasHonoree) {
      wasHonoree = true;
      const prevAmt = subMap[activePerson.id] * mult;
      triggerTreatSurprise(occasion, prevAmt);
    } else if (!activePerson.honoree || occasion === "None") {
      wasHonoree = false;
    }
  }

  const hp = document.getElementById('honoree-pills'); hp.innerHTML = "";
  diners.forEach(d => { const b = document.createElement('button'); b.className = `pill ${d.honoree ? 'pill-amber' : ''}`; b.textContent = d.honoree ? `✓ ${displayName(d)}` : displayName(d); b.onclick = () => toggleHonoree(d.id); hp.appendChild(b); });

  const cb = document.getElementById('cover-buttons'); cb.innerHTML = "";
  const coverCandidates = isGuest
    ? diners.filter(d => d.id === activeDinerId)
    : diners;
  coverCandidates.forEach(d => {
    const act = vols.includes(d.id);
    const b = document.createElement('button');
    b.className = `pill ${act ? 'pill-dark' : ''}`;
    b.textContent = isGuest
      ? (act ? `✓ Covering Whole Bill (${displayName(d)})` : `👑 Cover the Whole Bill (${displayName(d)})`)
      : (act ? `👑 ${displayName(d)}` : displayName(d));
    b.onclick = () => toggleVol(d.id);
    cb.appendChild(b);
  });

  const st = document.getElementById('cover-status');
  if (winnerId !== null) { st.classList.remove('hidden'); st.textContent = `👑 ${displayName(diners.find(d => d.id === winnerId))} covers the whole bill! ${reasonTxt ? '(' + reasonTxt + ')' : ''}`; }
  else if (splitVols) { st.classList.remove('hidden'); st.textContent = `🤝 Split evenly ${vols.length} ways!`; }
  else st.classList.add('hidden');

  const dList = document.getElementById('diners-list');
  dList.innerHTML = "";
  diners.forEach(d => {
    const amt = due[d.id] || 0;
    const nameHtml = isGuest
      ? `<span style="font-weight:800; font-size:14px;">${displayName(d)}</span>`
      : `<input type="text" value="${d.name}" onchange="renameDiner(${d.id},this.value)" style="font-weight:800; font-size:13px; border:1px dashed #cbd5e1; border-radius:6px; padding:2px 6px; width:125px;" />`;
    const confBadge = d.confirmed
      ? `<span style="font-size:10px; font-weight:800; background:#d1fae5; color:#065f46; padding:2px 6px; border-radius:99px; margin-left:6px;">✅ Confirmed</span>`
      : "";
    dList.innerHTML += `
      <div class="card" style="padding:10px 12px;">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <div>${nameHtml}${confBadge}<div style="font-size:11px; color:#64748b; margin-top:2px;">Method: ${d.pay}</div></div>
          <div style="font-weight:800; font-size:15px;">$${amt.toFixed(2)}</div>
        </div>
      </div>`;
  });
}

async function openQRShare() {
  document.getElementById('qr-modal').classList.remove('hidden');
  const payload = { merchantName, taxRate, tipRate, diners, tableItems, occasion, vols, winnerId, splitVols, reasonTxt };
  let url = "";
  try {
    const res = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    const { id } = await res.json();
    currentSessionId = id;
    document.getElementById('merchant-sub').textContent = `${merchantName} | Live #${id}`;
    url = `${window.location.origin}/?s=${id}&g=1`;
  } catch (e) {
    url = `${window.location.origin}/?g=1#data=${btoa(encodeURIComponent(JSON.stringify(payload)))}`;
  }
  document.getElementById('qr-share-url').value = url;
  document.getElementById('qrcode-box').innerHTML = `<img src="/api/qr?url=${encodeURIComponent(url)}" style="width:185px; height:185px;" />`;
}

async function syncToServerIfLive() {
  if (!currentSessionId) return;
  try {
    if (isGuest && activeDinerId) {
      const me = diners.find(d => d.id === activeDinerId);
      const claimedItemIds = tableItems.filter(it => it.claimers.includes(activeDinerId)).map(it => it.id);
      const r = await fetch(`/api/session/${currentSessionId}/merge`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ guest: me, claimedItemIds, vols, winnerId, splitVols, reasonTxt })
      });
      if (r.ok) applyLoadedState(await r.json());
    } else if (!isGuest) {
      const payload = { merchantName, taxRate, tipRate, diners, tableItems, occasion, vols, winnerId, splitVols, reasonTxt };
      await fetch("/api/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: currentSessionId, ...payload })
      });
    }
  } catch (e) {}
}

function copyShareLink() { const i = document.getElementById('qr-share-url'); i.select(); navigator.clipboard?.writeText(i.value); alert("Guest link copied!"); }

function saveToWallet() {
  const grand = tableItems.reduce((a, it) => a + it.p, 0) * (1 + taxRate + tipRate);
  wallet.unshift({ id: Date.now(), place: merchantName, date: new Date().toLocaleDateString(), total: grand, photo: lastReceiptPhoto });
  persistWallet(); switchTab('wallet');
}

function renderWallet() {
  document.getElementById('wallet-count').textContent = `${wallet.length} Saved`;
  const list = document.getElementById('wallet-list'); list.innerHTML = "";
  wallet.forEach(r => {
    list.innerHTML += `<div class="card"><div style="display:flex; justify-content:space-between; font-weight:800;"><span>${r.place}</span><span>$${r.total.toFixed(2)}</span></div><div style="font-size:11px; color:#64748b;">${r.date}</div>${r.photo ? `<img src="${r.photo}" style="width:100%; max-height:130px; object-fit:cover; border-radius:8px; margin-top:8px;" />` : ''}<button class="pill" style="margin-top:8px; color:#e11d48; background:#fff1f2; border-color:#fecdd3;" onclick="delId=${r.id}; document.getElementById('del-modal').classList.remove('hidden');">🗑️ Delete Receipt</button></div>`;
  });
}

function confirmDel() { wallet = wallet.filter(r => r.id !== delId); persistWallet(); document.getElementById('del-modal').classList.add('hidden'); renderWallet(); }
function installQuickTreat() { alert("To install QuickTreat:\n• iPhone: Tap Share (□↑) -> Add to Home Screen\n• Android: Tap Menu (⋮) -> Install App"); }

function applyLoadedState(loaded) {
  merchantName = (loaded.merchantName || merchantName).replace(/[^\x20-\x7E]/g, '').trim();
  taxRate = loaded.taxRate ?? taxRate;
  tipRate = loaded.tipRate ?? tipRate;
  diners = loaded.diners || diners;
  tableItems = loaded.tableItems || [];
  occasion = loaded.occasion || "None";
  vols = loaded.vols || [];
  winnerId = loaded.winnerId ?? null;
  splitVols = loaded.splitVols || false;
  reasonTxt = loaded.reasonTxt || "";
  document.getElementById('merchant-sub').textContent = currentSessionId ? `${merchantName} | Live #${currentSessionId}` : merchantName;
}

async function boot() {
  const params = new URLSearchParams(window.location.search);
  const sid = params.get("s");
  let loaded = null;
  if (sid) {
    currentSessionId = sid;
    try { const r = await fetch(`/api/session/${sid}`); if (r.ok) loaded = await r.json(); } catch (e) {}
  } else if (window.location.hash.startsWith("#data=")) {
    try { loaded = JSON.parse(decodeURIComponent(atob(window.location.hash.slice(6)))); } catch (e) {}
  }

  if (loaded) applyLoadedState(loaded);
  applyRoleUI();

  // Live 2-second sync so both Host and Guest phones update automatically
  setInterval(async () => {
    if (!currentSessionId) return;
    try {
      const r = await fetch(`/api/session/${currentSessionId}`);
      if (r.ok) {
        const fresh = await r.json();
        applyLoadedState(fresh);
        render();
      }
    } catch (e) {}
  }, 2000);

  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  render();
}
boot();
</script>
</body>
</html>"""

@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse(content=HTML_UI, media_type="text/html; charset=utf-8")

if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
