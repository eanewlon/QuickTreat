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
    const CACHE = 'quicktreat-v2';
    self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(['/', '/manifest.json']))); self.skipWaiting(); });
    self.addEventListener('activate', e => { e.waitUntil(self.clients.claim()); });
    self.addEventListener('fetch', e => {
      if (e.request.method !== 'GET') return;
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
<meta name="apple-mobile-web-app-capable" content="yes" />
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
<div class="app">
  <div class="topbar">
    <div>
      <div><span class="brand">QuickTreat</span><span id="role-badge" class="badge-live">Host Mode</span></div>
      <div class="sub" id="merchant-sub">Ready to Scan Receipt</div>
    </div>
    <div class="nav-btns" id="host-nav">
      <button class="pill-green" onclick="openScanner()">📸 Scan</button>
      <button style="background:#4f46e5; color:#fff;" onclick="openQRShare()">📲 QR</button>
      <button id="tab-split" class="nav-active" onclick="switchTab('split')">Split</button>
      <button id="tab-wallet" class="nav-idle" onclick="switchTab('wallet')">Wallet</button>
    </div>
  </div>

  <!-- MAIN SPLIT VIEW (Adapts automatically for Host vs. Guest) -->
  <div id="view-split" class="content">

    <!-- GUEST-ONLY IDENTITY & WALLET DETECTOR BAR -->
    <div id="guest-panel" class="card card-indigo hidden">
      <div class="card-title" style="color:#3730a3;"><span>👋 Welcome to the Table!</span><span id="guest-due-badge" style="font-size:15px;">$0.00</span></div>
      <div class="card-desc" style="color:#4338ca;">Select your name (or add yourself) and tap the items you ordered below:</div>
      <div style="display:flex; gap:6px; margin-bottom:8px;">
        <select id="guest-name" class="input-sm">
          <option value="">Select your name...</option>
        </select>
        <input type="text" id="guest-new-name" placeholder="Or type your name..." class="input-sm" />
        <button class="pill pill-dark" onclick="joinAsNewGuest()">Join</button>
      </div>
      <div style="border-top:1px solid #c7d2fe; padding-top:8px; margin-top:4px;">
        <div style="font-size:11px; font-weight:800; color:#3730a3; margin-bottom:6px;">💳 PAY HOST / DETECT PHONE WALLETS:</div>
        <div class="btn-row">
          <button class="pill pill-dark" onclick="scanPhoneWallets()">🔍 Scan Phone Wallets</button>
          <button class="pill" onclick="setGuestPay('Cash')">💵 Cash</button>
          <button class="pill" onclick="setGuestPay('IOU')">🤝 IOU</button>
        </div>
        <div id="detected-wallets" class="btn-row hidden" style="margin-top:8px;"></div>
        <div id="guest-cash-box" class="hidden" style="margin-top:8px; background:#ecfdf5; padding:8px; border-radius:8px; font-size:12px; color:#065f46; font-weight:700;">
          Handing Host ($): <input type="number" id="guest-cash-in" value="20" oninput="updateGuestCash(this.value)" style="width:65px; padding:3px 6px; border-radius:6px; border:1px solid #a7f3d0;" />
          <span id="guest-change-out" style="margin-left:8px;">Change: $0.00</span>
        </div>
      </div>
    </div>

    <!-- HOST-ONLY QUICK START / SCAN PROMPT -->
    <div id="host-empty-card" class="card" style="text-align:center; padding:22px 14px;">
      <div style="font-size:28px; margin-bottom:6px;">🧾</div>
      <div style="font-size:15px; font-weight:800;">Start a New Bill Split</div>
      <p style="font-size:12px; color:#64748b; margin:4px 0 12px;">Snap any restaurant or store receipt, or add items manually below.</p>
      <button class="btn-primary" style="background:#10b981;" onclick="openScanner()">📸 Scan Receipt Camera</button>
    </div>

    <!-- MASTER ITEM CHECKLIST (Visible to BOTH Host & Guests!) -->
    <div id="items-card" class="card hidden">
      <div class="card-title">
        <span>📋 Receipt Items (Tap to Claim)</span>
        <span id="active-claimer-label" style="font-size:11px; color:#10b981;">Claiming as: You (Host)</span>
      </div>
      <div class="card-desc">Tap an item to assign it to the active person (tap again to share or unclaim):</div>
      <div id="active-person-pills" class="btn-row" style="margin-bottom:8px;"></div>
      <div id="master-items-list"></div>
      <div id="host-add-item-row" style="display:flex; gap:6px; margin-top:10px; padding-top:10px; border-top:1px solid #f1f5f9;">
        <input type="text" id="quick-item-name" class="input-sm" placeholder="Add item..." style="flex:2;" />
        <input type="number" id="quick-item-price" class="input-sm" placeholder="$0.00" step="0.01" style="flex:1;" />
        <button class="pill pill-dark" onclick="quickAddItem()">+ Add</button>
      </div>
    </div>

    <!-- CELEBRATION / TREAT BANNER -->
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

    <!-- COVER WHOLE BILL / CHECK-FIGHT -->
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

<!-- MODALS: SCANNER, QR SHARE, CHECK-FIGHT, DELETE WARNING -->
<div id="scan-modal" class="modal-bg hidden"><div class="modal"><div style="display:flex; justify-content:space-between;"><span style="font-size:11px; font-weight:800; color:#065f46; background:#d1fae5; padding:3px 9px; border-radius:99px;">📸 OFFLINE RECEIPT OCR</span><button onclick="document.getElementById('scan-modal').classList.add('hidden')" style="border:none; background:none; font-size:18px; cursor:pointer;">✕</button></div><input type="file" id="receipt-file" accept="image/*" capture="environment" class="hidden" onchange="processReceiptImage(event)" /><button class="btn-primary" style="margin-top:12px; background:#10b981;" onclick="document.getElementById('receipt-file').click()">📷 Snap Receipt Photo</button><div id="ocr-progress" class="hidden" style="margin-top:10px; padding:10px; background:#f1f5f9; border-radius:10px; font-size:12px; font-weight:700; text-align:center;"></div><div id="scanned-editor" class="hidden" style="margin-top:10px;"><input type="text" id="scan-merchant" class="input-sm" placeholder="Store / Restaurant Name" style="margin-bottom:8px; font-weight:700;" /><div id="scanned-items-box" style="max-height:170px; overflow-y:auto;"></div><div style="display:flex; gap:6px; margin-top:8px;"><input type="text" id="add-item-name" class="input-sm" placeholder="Item name (optional)" style="flex:2;" /><input type="number" id="add-item-price" class="input-sm" placeholder="$0.00" step="0.01" style="flex:1;" /><button class="pill pill-dark" onclick="addManualScanItem()">+</button></div><details style="margin-top:8px; font-size:11px;"><summary style="cursor:pointer; font-weight:700;">🔍 Raw Scanned Text</summary><pre id="raw-ocr-debug" style="white-space:pre-wrap; background:#f1f5f9; padding:6px; border-radius:6px; max-height:90px; overflow-y:auto;"></pre></details><button class="btn-primary" style="margin-top:10px;" onclick="applyScannedReceipt()">✓ Load Items to Table</button></div></div></div>
<div id="qr-modal" class="modal-bg hidden"><div class="modal" style="text-align:center;"><div style="display:flex; justify-content:space-between;"><span id="qr-mode-badge" style="font-size:11px; font-weight:800; color:#3730a3; background:#eef2ff; padding:3px 9px; border-radius:99px;">📲 GUEST QR LINK</span><button onclick="document.getElementById('qr-modal').classList.add('hidden')" style="border:none; background:none; font-size:18px; cursor:pointer;">✕</button></div><div style="font-size:15px; font-weight:800; margin-top:8px;">Friends Scan to Claim Their Items</div><div id="qrcode-box" style="display:flex; justify-content:center; margin:14px auto; padding:10px; border:1px solid #e2e8f0; border-radius:14px; width:fit-content;"></div><input type="text" id="qr-share-url" readonly class="input-sm" style="text-align:center; font-size:11px; margin-bottom:8px;" /><button class="btn-primary" onclick="copyShareLink()">📋 Copy Guest Link</button></div></div>
<div id="cf-modal" class="modal-bg hidden"><div class="modal"><div style="display:flex; justify-content:space-between;"><span style="font-size:11px; font-weight:800; color:#e11d48; background:#ffe4e6; padding:3px 9px; border-radius:99px;">⚔️ CHECK-FIGHT!</span><button onclick="document.getElementById('cf-modal').classList.add('hidden')" style="border:none; background:none; font-size:18px; cursor:pointer;">✕</button></div><div id="cf-title" style="font-size:15px; font-weight:800; margin-top:6px;"></div><div id="cf-reasons" style="max-height:210px; overflow-y:auto; margin-top:6px;"></div><div class="modal-actions"><button id="cf-split-btn" class="pill" style="padding:10px; font-weight:800;" onclick="resolveSplit()">🤝 Split</button><button id="cf-rand-btn" class="pill pill-dark" style="padding:10px; font-weight:800; background:#4f46e5;" onclick="resolveRandom()">🎲 Coin Flip</button></div><div id="cf-anim" class="hidden" style="margin-top:8px; text-align:center; padding:8px; background:#eef2ff; color:#3730a3; border-radius:8px; font-weight:800;"></div></div></div>
<div id="del-modal" class="modal-bg hidden"><div class="modal"><div style="font-size:15px; font-weight:800; color:#b45309;">⚠️ Delete Receipt Permanently?</div><p style="font-size:12px; color:#475569; margin-top:6px;">Keep it if you need proof against double charges, tax write-offs, or pending IOUs.</p><div class="modal-actions"><button class="pill pill-dark" style="padding:10px;" onclick="document.getElementById('del-modal').classList.add('hidden')">Keep Receipt</button><button class="pill" style="padding:10px; background:#e11d48; color:#fff; border-color:#e11d48;" onclick="confirmDel()">Yes, Delete</button></div></div></div>

<script>
const isGuest = new URLSearchParams(window.location.search).get("g") === "1";
let merchantName = "New Receipt", taxRate = 0.08725, tipRate = 0.20;
let diners = [{ id: 1, name: "You (Host)", honoree: false, pay: "Card", cash: 0 }];
let activeDinerId = 1;
let tableItems = []; // Each item: { id, n, p, claimers: [dinerId, ...] }
let occasion = "None", vols = [], winnerId = null, splitVols = false, reasonTxt = "", delId = null;
let wallet = JSON.parse(localStorage.getItem('qt_wallet') || '[]');
const reasons = ["💼 Company reimbursement", "🧾 Tax write-off", "💳 Credit card points", "🎂 My celebration treat", "🤝 You got it last time"];
let scannedItems = [], lastReceiptPhoto = null, currentSessionId = null;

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
    document.getElementById('role-badge').textContent = "Guest View";
    document.getElementById('host-nav').classList.add('hidden');
    document.getElementById('host-empty-card').classList.add('hidden');
    document.getElementById('host-add-item-row').classList.add('hidden');
    document.getElementById('tax-card').classList.add('hidden');
    document.getElementById('add-person-btn').classList.add('hidden');
    document.getElementById('save-wallet-btn').classList.add('hidden');
    document.getElementById('guest-panel').classList.remove('hidden');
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
  syncToServerIfLive();
  render();
}

function selectGuestIdentity(id) {
  activeDinerId = parseInt(id);
  render();
}

function scanPhoneWallets() {
  const box = document.getElementById('detected-wallets');
  box.classList.remove('hidden');
  const ua = navigator.userAgent || "";
  const isIOS = /iPhone|iPad|iPod/i.test(ua);
  const isAndroid = /Android/i.test(ua);
  const due = document.getElementById('guest-due-badge').textContent.replace('$', '');
  let btns = [];
  if (isIOS) btns.push(`<a href="sms:&body=Sending%20$${due}%20for%20${encodeURIComponent(merchantName)}" class="pill pill-dark" style="text-decoration:none;">🍎 Apple Cash</a>`);
  if (isAndroid) btns.push(`<a href="https://google.com" target="_blank" class="pill pill-dark" style="text-decoration:none;">🤖 Google Wallet</a>`);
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
  syncToServerIfLive();
  render();
}

function updateGuestCash(val) {
  const me = diners.find(d => d.id === activeDinerId);
  if (me) me.cash = parseFloat(val) || 0;
  syncToServerIfLive();
  render();
}
function toggleItemClaim(itemId) {
  const item = tableItems.find(i => i.id === itemId);
  if (!item) return;
  if (item.claimers.includes(activeDinerId)) {
    item.claimers = item.claimers.filter(id => id !== activeDinerId);
  } else {
    item.claimers.push(activeDinerId);
  }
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
  activeDinerId = newId;
  render();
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
function setOccasion(o) { occasion = o; document.getElementById('occ-label').textContent = o; document.getElementById('honoree-box').classList.toggle('hidden', o === 'None'); if (o === 'None') diners.forEach(d => d.honoree = false); render(); }
function toggleHonoree(id) { const d = diners.find(x => x.id === id); if (!d.honoree && diners.filter(x => x.honoree).length >= 2) return alert("Free Celebration Mode covers up to 2 people!"); d.honoree = !d.honoree; render(); }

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
  const file = e.target.files[0];
  if (!file) return;
  const prog = document.getElementById('ocr-progress');
  prog.classList.remove('hidden');
  prog.textContent = "⏳ Optimizing photo on device...";

  if (typeof Tesseract === "undefined") {
    prog.textContent = "⚠️ Offline OCR engine not loaded. Add items manually:";
    document.getElementById('scanned-editor').classList.remove('hidden');
    return;
  }

  try {
    const safeImg = await prepareMobileReceipt(file);
    const worker = await Tesseract.createWorker('eng', 1, {
      logger: m => {
        if (m.status === 'recognizing text') {
          prog.textContent = `⏳ Reading receipt offline... ${Math.round(m.progress * 100)}%`;
        }
      }
    });
    const { data: { text } } = await worker.recognize(safeImg);
    await worker.terminate();

    parseReceiptText(text);
    prog.classList.add('hidden');
    document.getElementById('scanned-editor').classList.remove('hidden');
  } catch (err) {
    prog.textContent = `⚠️ Error (${err.message || err}) — enter items manually below:`;
    document.getElementById('scanned-editor').classList.remove('hidden');
  }
}

function prepareMobileReceipt(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const maxW = 1000;
        const scale = img.width > maxW ? maxW / img.width : 1;
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);

        const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const d = imgData.data;
        for (let i = 0; i < d.length; i += 4) {
          const g = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
          const boosted = Math.min(255, Math.max(0, (g - 128) * 1.4 + 128));
          d[i] = d[i + 1] = d[i + 2] = boosted;
        }
        ctx.putImageData(imgData, 0, 0);
        const dataUrl = canvas.toDataURL('image/jpeg', 0.80);
        lastReceiptPhoto = dataUrl;
        resolve(dataUrl);
        resolve(canvas.toDataURL('image/jpeg', 0.85));
      };
      img.onerror = () => reject(new Error("Image decode failed"));
      img.src = reader.result;
    };
    reader.onerror = () => reject(new Error("File read failed"));
    reader.readAsDataURL(file);
  });
}

function parseReceiptText(rawText) {
  const debugBox = document.getElementById('raw-ocr-debug');
  if (debugBox) debugBox.textContent = rawText;

  const lines = rawText.split('\n').map(l => l.trim()).filter(Boolean);
  const storeLine = lines.slice(0, 4).find(l => /[a-zA-Z]{3,}/.test(l) && !/\d{3}[-.\s]\d{3}/.test(l));
  document.getElementById('scan-merchant').value = storeLine || "Scanned Receipt";

  scannedItems = [];
  const stopWords = /\b(subtotal|sub total|sub-total|amount due|balance due|total due|grand total|total)\b/i;
  const noiseWords = /\b(reg\b|was\b|you saved|savings|account|inv\b|invoice|order\b|table\b|server\b|guest\b|check\b|station|cashier|clerk|tel|fax|www\.|http)/i;
  const discountWords = /\b(disc|discount|coupon|promo|void|off)\b/i;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];

    // 1. Stop scanning once we reach the receipt's totals section
    if (stopWords.test(line) && !discountWords.test(line)) break;

    // 2. Skip header metadata, phone numbers, dates, and informational "Reg/Was" price lines
    if (noiseWords.test(line) || /\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b/.test(line)) continue;

    // 3. Handle universal discounts/credits (leading "-1.50" or trailing "1.50-")
    const negMatch = line.match(/(?:-\s*\$?(\d{1,4}[.,]\d{2})|\$?(\d{1,4}[.,]\d{2})\s*-)(?:\s*[a-zA-Z]{0,3})?$/);
    if ((negMatch || discountWords.test(line)) && scannedItems.length > 0) {
      const rawDisc = negMatch ? (negMatch[1] || negMatch[2]) : (line.match(/(\d{1,4}[.,]\d{2})/) || [])[1];
      if (rawDisc) {
        const discAmt = parseFloat(rawDisc.replace(',', '.'));
        const prev = scannedItems[scannedItems.length - 1];
        if (discAmt > 0 && discAmt <= prev.p) {
          prev.p = Math.round((prev.p - discAmt) * 100) / 100;
        }
      }
      continue;
    }

    // 4. Strip percentages (e.g. "8.725%") so they aren't mistaken for prices, then find currency amounts
    const cleanedLine = line.replace(/\d+(\.\d+)?\s*%/g, '');
    const normalized = cleanedLine.replace(/(\d{1,4})[.,\s](\d{2})(?=\s*[a-zA-Z]{0,3}$)/g, '$1.$2');
    const prices = [...normalized.matchAll(/\$?\b(\d{1,4}\.\d{2})\b/g)];

    if (prices.length > 0) {
      const price = parseFloat(prices[prices.length - 1][1]);
      let name = normalized.slice(0, prices[0].index).replace(/[^a-zA-Z0-9\s\-&',./]/g, '').trim();
      name = name.replace(/^\d{4,}\s*/, '').replace(/\b\d+\s*@\s*$/, '').trim();

      // If the price line had no letters (multi-line receipt layout), look 1 line above for the item name
      if (!/[a-zA-Z]{2,}/.test(name) && i > 0 && !noiseWords.test(lines[i - 1])) {
        const prevClean = lines[i - 1].replace(/^\d{4,}\s*/, '').replace(/[^a-zA-Z0-9\s\-&',./]/g, '').trim();
        if (/[a-zA-Z]{2,}/.test(prevClean)) name = prevClean;
      }

      if (/[a-zA-Z]{2,}/.test(name) && price > 0 && price < 5000) {
        scannedItems.push({ n: name, p: price, ownerIdx: 0 });
      }
    }
  }

  if (scannedItems.length === 0) scannedItems.push({ n: "Item 1 (Tap to Edit)", p: 0.00, ownerIdx: 0 });
  renderScannedItems();
}

function renderScannedItems() {
  const box = document.getElementById('scanned-items-box');
  box.innerHTML = "";
  scannedItems.forEach((item, idx) => {
    const owner = diners[item.ownerIdx % diners.length];
    const row = document.createElement('div');
    row.className = "scan-item";
    row.style.gap = "6px";
    row.innerHTML = `
      <input type="text" value="${item.n}" onchange="scannedItems[${idx}].n = this.value"
        style="flex:2; border:1px solid #e2e8f0; border-radius:6px; padding:4px 6px; font-size:12px; font-weight:600;" />
      <input type="number" step="0.01" value="${item.p.toFixed(2)}" onchange="scannedItems[${idx}].p = parseFloat(this.value) || 0"
        style="width:68px; border:1px solid #e2e8f0; border-radius:6px; padding:4px 6px; font-size:12px; font-weight:700; text-align:right;" />
      <button class="pill pill-dark" style="padding:4px 8px; font-size:11px; white-space:nowrap;" onclick="cycleScanOwner(${idx})">${owner.name} ↻</button>
      <button onclick="scannedItems.splice(${idx}, 1); renderScannedItems();" style="border:none; background:none; color:#e11d48; font-weight:800; cursor:pointer;">✕</button>
    `;
    box.appendChild(row);
  });
}

function cycleScanOwner(idx) { scannedItems[idx].ownerIdx = (scannedItems[idx].ownerIdx + 1) % diners.length; renderScannedItems(); }

function addManualScanItem() {
  const nameInput = document.getElementById('add-item-name');
  const priceInput = document.getElementById('add-item-price');
  const p = parseFloat(priceInput.value);
  if (isNaN(p) || p <= 0) return;

  // If left blank on a handwritten ticket, auto-label as "Item #X" for rapid entry
  const n = nameInput.value.trim() || `Item #${scannedItems.length + 1}`;
  scannedItems.push({ n, p, ownerIdx: 0 });
  nameInput.value = "";
  priceInput.value = "";
  priceInput.focus(); // Keeps the numeric keypad open for the next handwritten price!
  renderScannedItems();
}


function applyScannedReceipt() {
  merchantName = document.getElementById('scan-merchant').value.trim() || "Scanned Receipt";
  document.getElementById('merchant-sub').textContent = merchantName;
  diners.forEach(d => d.items = []);
  scannedItems.forEach(item => diners[item.ownerIdx % diners.length].items.push({ n: item.n, p: item.p }));

  // Auto-set 0% tip if the merchant looks like a retail/hardware/grocery store
  if (/(bomgaars|walmart|target|lowes|home depot|grocery|market|hardware|auto|tractor)/i.test(merchantName)) {
    setTipPreset(0);
  }
  closeScanner();
  render();
}

function switchTab(t) {
  document.getElementById('view-split').classList.toggle('hidden', t !== 'split');
  document.getElementById('view-wallet').classList.toggle('hidden', t !== 'wallet');
  document.getElementById('tab-split').className = t === 'split' ? 'nav-active' : 'nav-idle';
  document.getElementById('tab-wallet').className = t === 'wallet' ? 'nav-active' : 'nav-idle';
  if (t === 'wallet') renderWallet();
}

function setOccasion(o) {
  occasion = o; document.getElementById('occ-label').textContent = o;
  document.getElementById('honoree-box').classList.toggle('hidden', o === 'None');
  if (o === 'None') diners.forEach(d => d.honoree = false);
  render();
}

function toggleHonoree(id) {
  const d = diners.find(x => x.id === id);
  if (!d.honoree && diners.filter(x => x.honoree).length >= 2) return alert("Free Celebration Mode covers an individual or couple (up to 2)!");
  d.honoree = !d.honoree; render();
}

function toggleVol(id) {
  splitVols = false; reasonTxt = "";
  if (vols.includes(id)) { vols = vols.filter(v => v !== id); winnerId = vols.length === 1 ? vols[0] : null; }
  else { vols.push(id); if (vols.length === 1) winnerId = id; else { winnerId = null; openCF(); } }
  render();
}

function openCF() {
  const c = vols.length;
  document.getElementById('cf-title').textContent = `${c}-Way Check-Fight (${vols.map(i => diners.find(d => d.id === i).name).join(", ")})`;
  document.getElementById('cf-anim').classList.add('hidden');
  document.getElementById('cf-split-btn').textContent = c === 2 ? "🤝 Split 50/50" : `🤝 Split ${c} Ways`;
  document.getElementById('cf-rand-btn').textContent = c === 2 ? "🎲 Coin Flip" : `🎡 Random Draw (${c})`;
  const box = document.getElementById('cf-reasons'); box.innerHTML = "";
  vols.forEach(vId => {
    const p = diners.find(d => d.id === vId), div = document.createElement('div'); div.className = "claim-box";
    div.innerHTML = `<div style="font-size:12px; font-weight:800; margin-bottom:4px;">${p.name}'s Claim:</div>`;
    reasons.forEach(r => {
      const b = document.createElement('button'); b.className = "reason-btn"; b.textContent = r;
      b.onclick = () => { winnerId = vId; splitVols = false; reasonTxt = r; closeCF(); render(); };
      div.appendChild(b);
    });
    box.appendChild(div);
  });
  document.getElementById('cf-modal').classList.remove('hidden');
}

function closeCF() { document.getElementById('cf-modal').classList.add('hidden'); }
function resolveSplit() { splitVols = true; winnerId = null; reasonTxt = `Split ${vols.length} ways`; closeCF(); render(); }
function resolveRandom() {
  const anim = document.getElementById('cf-anim'); anim.classList.remove('hidden'); let t = 0;
  const iv = setInterval(() => {
    anim.textContent = `🎯 Picking... ${diners.find(d => d.id === vols[t % vols.length]).name}`;
    if (++t > 10) { clearInterval(iv); winnerId = vols[Math.floor(Math.random() * vols.length)]; splitVols = false; reasonTxt = "Won Random Tie-Breaker!"; closeCF(); render(); }
  }, 85);
}

function cyclePay(id) {
  const m = ["Venmo", "Cash", "IOU", "Card"], d = diners.find(x => x.id === id);
  d.pay = m[(m.indexOf(d.pay) + 1) % m.length];
  if (d.pay === "Cash" && d.cash === 0) d.cash = 40;
  render();
}

async function openQRShare() {
  document.getElementById('qr-modal').classList.remove('hidden');
  const qrBox = document.getElementById('qrcode-box');
  qrBox.innerHTML = "<div style='font-size:12px; color:#64748b; padding:20px;'>Generating QR...</div>";
  const badge = document.getElementById('qr-mode-badge');

  const payload = { merchantName, taxRate, tipRate, diners, occasion, vols, winnerId, splitVols, reasonTxt };
  let shareUrl = "";

  try {
    const res = await fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error("Offline");
    const { id } = await res.json();
    shareUrl = `${window.location.origin}/?s=${id}`;
    badge.textContent = "🟢 LIVE TABLE SYNC QR";
  } catch (e) {
    const encoded = btoa(encodeURIComponent(JSON.stringify(payload)));
    shareUrl = `${window.location.origin}/#data=${encoded}`;
    badge.textContent = "📴 OFFLINE ZERO-SIGNAL QR";
  }

  document.getElementById('qr-share-url').value = shareUrl;
  qrBox.innerHTML = `<img src="/api/qr?url=${encodeURIComponent(shareUrl)}" alt="Table QR Code" style="width:190px; height:190px; display:block;" />`;
}

function copyShareLink() {
  const input = document.getElementById('qr-share-url');
  input.select();
  navigator.clipboard?.writeText(input.value);
  alert("Table link copied! Send via text or AirDrop.");
}

async function loadSharedSessionOnBoot() {
  const params = new URLSearchParams(window.location.search);
  const sid = params.get("s");
  let loaded = null;

  if (sid) {
    try {
      const res = await fetch(`/api/session/${sid}`);
      if (res.ok) loaded = await res.json();
    } catch (e) {}
  } else if (window.location.hash.startsWith("#data=")) {
    try {
      loaded = JSON.parse(decodeURIComponent(atob(window.location.hash.slice(6))));
    } catch (e) {}
  }

  if (loaded) {
    merchantName = loaded.merchantName || merchantName;
    taxRate = loaded.taxRate ?? taxRate;
    tipRate = loaded.tipRate ?? tipRate;
    diners = loaded.diners || diners;
    occasion = loaded.occasion || "None";
    vols = loaded.vols || [];
    winnerId = loaded.winnerId ?? null;
    splitVols = loaded.splitVols || false;
    reasonTxt = loaded.reasonTxt || "";
    document.getElementById('merchant-sub').textContent = merchantName;
    document.getElementById('tax-input').value = (taxRate * 100).toFixed(3).replace(/\.?0+$/, '');
    document.getElementById('tip-input').value = Math.round(tipRate * 100);
    render();
  }
}
loadSharedSessionOnBoot();

function render() {
  const raw = diners.map(d => ({ id: d.id, tot: d.items.reduce((a, i) => a + i.p, 0) * (1 + taxRate + tipRate) }));
  const grand = raw.reduce((a, r) => a + r.tot, 0);
  document.getElementById('grand-total').textContent = `Total: $${grand.toFixed(2)}`;
  let due = {}; diners.forEach(d => due[d.id] = 0);

  if (winnerId !== null) due[winnerId] = grand;
  else if (splitVols && vols.length) vols.forEach(v => due[v] = grand / vols.length);
  else {
    const freeTot = raw.filter(r => diners.find(d => d.id === r.id).honoree).reduce((a, b) => a + b.tot, 0);
    const payers = raw.filter(r => !diners.find(d => d.id === r.id).honoree);
    const extra = payers.length ? freeTot / payers.length : 0;
    payers.forEach(p => due[p.id] = p.tot + extra);
  }

  const hp = document.getElementById('honoree-pills'); hp.innerHTML = "";
  diners.forEach(d => { const b = document.createElement('button'); b.className = `pill ${d.honoree ? 'pill-amber' : ''}`; b.textContent = d.honoree ? `✓ ${d.name}` : d.name; b.onclick = () => toggleHonoree(d.id); hp.appendChild(b); });

  const cb = document.getElementById('cover-buttons'); cb.innerHTML = "";
  diners.forEach(d => { const act = vols.includes(d.id), b = document.createElement('button'); b.className = `pill ${act ? 'pill-dark' : ''}`; b.textContent = act ? `👑 ${d.name}` : d.name; b.onclick = () => toggleVol(d.id); cb.appendChild(b); });

  const st = document.getElementById('cover-status');
  if (winnerId !== null) { st.classList.remove('hidden'); st.textContent = `👑 ${diners.find(d => d.id === winnerId).name} covers the whole bill! ${reasonTxt ? '(' + reasonTxt + ')' : ''}`; }
  else if (splitVols) { st.classList.remove('hidden'); st.textContent = `🤝 Bill split evenly ${vols.length} ways!`; }
  else st.classList.add('hidden');

  const list = document.getElementById('diners-list'); list.innerHTML = "";
  diners.forEach(d => {
    const amt = due[d.id], card = document.createElement('div'); card.className = "card";
    const tag = (d.honoree && occasion !== "None" && !winnerId && !splitVols) ? `<span style="font-size:10px; background:#fef3c7; color:#92400e; padding:2px 6px; border-radius:99px; margin-left:6px;">${occasion}</span>` : "";
    const cash = (d.pay === "Cash" && amt > 0) ? `<div class="cash-bar"><span>💵 Handing $${d.cash.toFixed(2)} cash</span><span>Change: $${Math.max(0, d.cash - amt).toFixed(2)}</span></div>` : "";
    const itemsDesc = d.items.length ? d.items.map(i => `${i.n} ($${i.p.toFixed(2)})`).join(", ") : "No items assigned";
    card.innerHTML = `
      <div class="diner-row">
        <div style="flex:1; padding-right:8px;">
          <div style="display:flex; align-items:center; gap:4px;">
            <input type="text" value="${d.name}" onchange="renameDiner(${d.id}, this.value)"
              style="font-weight:800; font-size:14px; border:1px dashed #cbd5e1; border-radius:6px; padding:2px 6px; width:125px; color:#0f172a;" />
            ${tag}
            <button onclick="removeDiner(${d.id})" title="Remove person" style="border:none; background:none; color:#94a3b8; font-size:12px; cursor:pointer; padding:2px 4px;">✕</button>
          </div>
          <div class="diner-items">${itemsDesc}</div>
        </div>
        <div>
          <div class="diner-price">$${amt.toFixed(2)}</div>
          <button class="pay-tag" onclick="cyclePay(${d.id})">Pay: ${d.pay} ↻</button>
        </div>
      </div>${cash}`;
    list.appendChild(card);
  });
}

function saveToWallet() {
  const grand = diners.reduce((a, d) => a + d.items.reduce((s, i) => s + i.p, 0) * (1 + taxRate + tipRate), 0);
  const noteTxt = winnerId ? `Covered by ${diners.find(d => d.id === winnerId).name}` : (splitVols ? `Split ${vols.length} ways` : "Table Split");
  wallet.unshift({
    id: Date.now(),
    place: merchantName,
    date: new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }),
    total: grand,
    note: noteTxt,
    occasion,
    taxRate,
    tipRate,
    diners: JSON.parse(JSON.stringify(diners)),
    photo: lastReceiptPhoto
  });
  persistWallet();
  switchTab('wallet');
}

function renderWallet() {
  document.getElementById('wallet-count').textContent = `${wallet.length} Saved`;
  const list = document.getElementById('wallet-list'); list.innerHTML = "";
  wallet.forEach(r => {
    const el = document.createElement('div'); el.className = "card";
    const imgHtml = r.photo ? `<img src="${r.photo}" alt="Receipt" style="width:100%; max-height:140px; object-fit:cover; border-radius:10px; margin-top:8px; border:1px solid #e2e8f0;" />` : "";
    el.innerHTML = `
      <div class="diner-row">
        <div>
          <div class="diner-name">${r.place}</div>
          <div class="diner-items">${r.date} • ${r.note}</div>
        </div>
        <div class="diner-price">$${r.total.toFixed(2)}</div>
      </div>
      ${imgHtml}
      <div style="display:flex; gap:8px; margin-top:10px;">
        <button class="pill pill-dark" style="flex:1;" onclick="downloadReceiptPDF(${r.id})">📄 Download PDF</button>
        <button class="pill" style="color:#e11d48; border-color:#fecdd3; background:#fff1f2;" onclick="delId=${r.id}; document.getElementById('del-modal').classList.remove('hidden');">🗑️ Delete</button>
      </div>`;
    list.appendChild(el);
  });
}

function closeDel() { delId = null; document.getElementById('del-modal').classList.add('hidden'); }
function confirmDel() {
  wallet = wallet.filter(r => r.id !== delId);
  persistWallet();
  closeDel();
  renderWallet();
}
function downloadReceiptPDF(id) {
  const r = wallet.find(x => x.id === id);
  if (!r) return;

  const esc = s => String(s).replace(/[()\\]/g, "\\$&");
  let lines = [
    `BT /F1 18 Tf 50 750 Td (${esc(r.place)}) Tj ET`,
    `BT /F1 11 Tf 50 730 Td (Date: ${esc(r.date)}  |  ${esc(r.note)}) Tj ET`,
    `BT /F1 12 Tf 50 705 Td (Total Amount: $${r.total.toFixed(2)}) Tj ET`
  ];

  let y = 675;
  (r.diners || []).forEach(d => {
    const itemsStr = (d.items || []).map(i => `${i.n} ($${i.p.toFixed(2)})`).join(", ") || "No items";
    lines.push(`BT /F1 10 Tf 50 ${y} Td (${esc(d.name)} [${esc(d.pay)}]: ${esc(itemsStr.slice(0, 75))}) Tj ET`);
    y -= 18;
  });

  if (r.photo) {
    lines.push(`BT /F1 10 Tf 50 ${Math.max(60, y - 15)} Td ([Original Receipt Photo Attached in QuickTreat Wallet]) Tj ET`);
  }

  const stream = lines.join("\n");
  const objs = [
    "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
    "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj",
    "3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj",
    `4 0 obj << /Length ${stream.length} >> stream\n${stream}\nendstream endobj`,
    "5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj"
  ];

  let pdf = "%PDF-1.4\n", offsets =[0];
  objs.forEach(o => { offsets.push(pdf.length); pdf += o + "\n"; });
  const xrefPos = pdf.length;
  pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`;
  offsets.slice(1).forEach(off => { pdf += String(off).padStart(10, "0") + " 00000 n \n"; });
  pdf += `trailer << /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xrefPos}\n%%EOF`;

  const blob = new Blob([pdf], { type: "application/pdf" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `QuickTreat_${r.place.replace(/[^a-zA-Z0-9]/g, "_")}_${r.id}.pdf`;
  link.click();
}

let deferredInstallPrompt = null;
window.addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault();
  deferredInstallPrompt = e;
});

function installQuickTreat() {
  if (deferredInstallPrompt) {
    deferredInstallPrompt.prompt();
    deferredInstallPrompt = null;
  } else {
    alert("To install QuickTreat on your phone:\n\n• iPhone (Safari): Tap the Share icon (□↑) at the bottom, then tap 'Add to Home Screen'.\n• Android (Chrome): Tap the menu (⋮) and tap 'Install App'.");
  }
}

if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('/sw.js').catch(() => {});
}

async function boot() {
  applyRoleUI();
  const params = new URLSearchParams(window.location.search);
  const sid = params.get("s");
  let loaded = null;
  if (sid) { currentSessionId = sid; try { const r = await fetch(`/api/session/${sid}`); if (r.ok) loaded = await r.json(); } catch (e) {} }
  else if (window.location.hash.startsWith("#data=")) { try { loaded = JSON.parse(decodeURIComponent(atob(window.location.hash.slice(6)))); } catch (e) {} }
  if (loaded) {
    merchantName = loaded.merchantName; taxRate = loaded.taxRate; tipRate = loaded.tipRate;
    diners = loaded.diners; tableItems = loaded.tableItems || []; occasion = loaded.occasion || "None";
    vols = loaded.vols || []; winnerId = loaded.winnerId ?? null; splitVols = loaded.splitVols || false; reasonTxt = loaded.reasonTxt || "";
    document.getElementById('merchant-sub').textContent = merchantName;
    if (isGuest && diners.length > 1) activeDinerId = diners[diners.length - 1].id;
  }
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});
  render();
}
boot();
</script>
</body>
</html>"""

@app.get("/", response_class=HTMLResponse)
async def home():
    return HTML_UI

if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))