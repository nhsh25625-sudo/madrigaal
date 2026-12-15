#!/usr/bin/env python3
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "madrigaal.zip"
WORK = ROOT / "build" / "madrigaal"
OUT = ROOT / "dist" / "madrigaal-music-store.zip"

def stop(msg):
    raise SystemExit(msg)

def read(rel):
    p = WORK / rel
    if not p.is_file():
        stop("Missing source file: " + rel)
    return p.read_text(encoding="utf-8")

def write(rel, data):
    p = WORK / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data, encoding="utf-8", newline="\n")

def once(s, old, new, label):
    n = s.count(old)
    if n != 1:
        stop("Patch failed at " + label + ": expected 1 anchor, found " + str(n))
    return s.replace(old, new, 1)

def extract():
    if not SRC.is_file():
        stop("madrigaal.zip was not found in repository root.")
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    with zipfile.ZipFile(SRC) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if not name.startswith("htdocs/"):
                continue
            rel = name[7:]
            if not rel or rel.endswith("/"):
                continue
            if rel in (".htaccess", "index.php", "app/config.php", "app/config.php.orig"):
                continue
            if rel.startswith("data/") or rel.startswith(".git/") or "/.git/" in rel:
                continue
            if Path(rel).name == ".htaccess":
                continue
            if rel.startswith("httpdocs/"):
                rel = "public/" + rel[len("httpdocs/"):]
            p = Path(rel)
            if p.is_absolute() or ".." in p.parts:
                stop("Unsafe archive path: " + name)
            target = WORK / p
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as a, target.open("wb") as b:
                shutil.copyfileobj(a, b)
    if not (WORK / "public/index.php").is_file() or not (WORK / "app/bootstrap.php").is_file():
        stop("The source ZIP has an unexpected layout.")
    (WORK / "data").mkdir(exist_ok=True)
    (WORK / "data/.gitkeep").write_text("", encoding="utf-8")

def normalize_paths():
    suffixes = {".php", ".css", ".js", ".json", ".md", ".txt", ".xml", ".webmanifest", ".sql", ".yml", ".yaml", ".conf", ".svg", ".html"}
    for p in WORK.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in suffixes:
            continue
        try:
            s = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if "httpdocs" in s:
            p.write_text(s.replace("httpdocs", "public"), encoding="utf-8", newline="\n")

def patch_config_example():
    rel = "app/config.example.php"
    s = read(rel)
    s = once(s, "'db_name' => 'bandregie',", "'db_name' => 'madrigaal',", "database name default")
    s = once(s, "'db_user' => 'bandregie',", "'db_user' => 'madrigaal',", "database user default")
    s = s.replace("The band's time zone.", "The store's time zone.")
    write(rel, s)

def patch_zarinpal():
    rel = "app/zarinpal.php"
    s = read(rel)
    s = once(s,
"""function zarinpal_api_base(): string {
  return zarinpal_sandbox()
    ? 'https://sandbox.zarinpal.com/pg/v4/payment/'
    : 'https://payment.zarinpal.com/pg/v4/payment/';
}""",
"""function zarinpal_api_base(?bool $sandbox = null): string {
  $sandbox ??= zarinpal_sandbox();
  return $sandbox
    ? 'https://sandbox.zarinpal.com/pg/v4/payment/'
    : 'https://payment.zarinpal.com/pg/v4/payment/';
}""", "API base")
    s = once(s,
"""function zarinpal_gateway_base(): string {
  return zarinpal_sandbox()
    ? 'https://sandbox.zarinpal.com/pg/StartPay/'
    : 'https://payment.zarinpal.com/pg/StartPay/';
}""",
"""function zarinpal_gateway_base(?bool $sandbox = null): string {
  $sandbox ??= zarinpal_sandbox();
  return $sandbox
    ? 'https://sandbox.zarinpal.com/pg/StartPay/'
    : 'https://www.zarinpal.com/pg/StartPay/';
}""", "production gateway URL")
    s = once(s,
"""function zarinpal_currency(): string {
  $c = strtoupper(trim(setting('shop_zarinpal_currency', 'IRR')));
  return in_array($c, ['IRR', 'IRT'], true) ? $c : 'IRR';
}""",
"""function zarinpal_currency(?string $override = null): string {
  $c = strtoupper(trim($override ?? setting('shop_zarinpal_currency', 'IRR')));
  return in_array($c, ['IRR', 'IRT'], true) ? $c : 'IRR';
}""", "currency helper")
    s = once(s,
"""function zarinpal_amount(int $toman): int {
  return max(1, zarinpal_currency() === 'IRR' ? $toman * 10 : $toman);
}""",
"""function zarinpal_amount(int $toman, ?string $currency = null): int {
  return max(1, zarinpal_currency($currency) === 'IRR' ? $toman * 10 : $toman);
}""", "amount helper")
    s = once(s,
"""  $body = json_decode((string) $antwort, true);
  return ['ok' => is_array($body), 'code' => $code, 'body' => is_array($body) ? $body : [], 'error' => $fehler];""",
"""  $body = json_decode((string) $antwort, true);
  $httpOk = $code >= 200 && $code < 300;
  return ['ok' => is_array($body) && $httpOk, 'code' => $code, 'body' => is_array($body) ? $body : [], 'error' => $fehler];""", "HTTP response validation")
    s = once(s, "  $metadata = ['order_id' => (string) $orderId];",
"""  $sandbox = zarinpal_sandbox();
  $currency = zarinpal_currency();
  $metadata = ['order_id' => (string) $orderId];""", "request environment snapshot")
    s = once(s,
"""    'amount' => zarinpal_amount($amountToman),
    'currency' => zarinpal_currency(),""",
"""    'amount' => zarinpal_amount($amountToman, $currency),
    'currency' => $currency,""", "request amount")
    s = once(s,
"""      'redirect' => zarinpal_gateway_base() . $body['data']['authority'],
      'message' => 'در حال انتقال به درگاه پرداخت…',""",
"""      'redirect' => zarinpal_gateway_base($sandbox) . $body['data']['authority'],
      'sandbox' => $sandbox ? 1 : 0,
      'currency' => $currency,
      'merchant' => $merchant,
      'message' => 'در حال انتقال به درگاه پرداخت…',""", "request response snapshot")
    old = """function zarinpal_verify(string $authority, int $amountToman): array {
  $merchant = zarinpal_merchant();
  if ($merchant === '') return ['ok' => false, 'message' => 'شناسه پذیرنده زرین‌پال تنظیم نشده است.'];

  $res = zarinpal_http(zarinpal_api_base() . 'verify.json', [
    'merchant_id' => $merchant,
    'authority' => $authority,
    'amount' => zarinpal_amount($amountToman),
  ]);"""
    new = """function zarinpal_verify(string $authority, int $amountToman, ?array $paymentContext = null): array {
  $paymentContext ??= [];
  $sandbox = array_key_exists('zarinpal_sandbox', $paymentContext)
    && $paymentContext['zarinpal_sandbox'] !== null
      ? (int) $paymentContext['zarinpal_sandbox'] === 1
      : zarinpal_sandbox();
  $merchant = trim((string) ($paymentContext['zarinpal_merchant'] ?? ''));
  if ($merchant === '') $merchant = zarinpal_merchant();
  $currency = zarinpal_currency(isset($paymentContext['zarinpal_currency'])
    ? (string) $paymentContext['zarinpal_currency'] : null);
  if ($merchant === '') return ['ok' => false, 'message' => 'شناسه پذیرنده زرین‌پال تنظیم نشده است.'];

  $res = zarinpal_http(zarinpal_api_base($sandbox) . 'verify.json', [
    'merchant_id' => $merchant,
    'authority' => $authority,
    'amount' => zarinpal_amount($amountToman, $currency),
    'currency' => $currency,
  ]);"""
    s = once(s, old, new, "verify using order snapshot")
    write(rel, s)

def patch_schema():
    rel = "app/schema.php"
    s = read(rel)
    s = once(s,
        "    subtotal_cents INT NOT NULL DEFAULT 0,\n    shipping_cents INT NOT NULL DEFAULT 0,",
        "    subtotal_cents INT NOT NULL DEFAULT 0,\n    discount_cents INT NOT NULL DEFAULT 0,\n    coupon_code VARCHAR(50) NOT NULL DEFAULT '',\n    shipping_cents INT NOT NULL DEFAULT 0,",
        "shop order create columns")
    s = once(s,
        "    card_pan VARCHAR(40) NULL,\n    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,",
        "    card_pan VARCHAR(40) NULL,\n    zarinpal_sandbox TINYINT(1) NULL DEFAULT NULL,\n    zarinpal_currency VARCHAR(3) NULL,\n    zarinpal_merchant VARCHAR(64) NULL,\n    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,",
        "payment environment create columns")
    coupon_ddl = """  "CREATE TABLE IF NOT EXISTS shop_coupons (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(50) NOT NULL,
    description VARCHAR(255) NOT NULL DEFAULT '',
    discount_type VARCHAR(10) NOT NULL DEFAULT 'percent',
    discount_value INT NOT NULL DEFAULT 0,
    min_order_cents INT NOT NULL DEFAULT 0,
    max_discount_cents INT NOT NULL DEFAULT 0,
    usage_limit INT NOT NULL DEFAULT 0,
    used_count INT NOT NULL DEFAULT 0,
    starts_at DATETIME NULL,
    expires_at DATETIME NULL,
    active TINYINT(1) NOT NULL DEFAULT 1,
    created_by INT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uniq_shop_coupon_code (code),
    INDEX idx_shop_coupon_active (active, expires_at)
  ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci",

"""
    s = once(s, '  "CREATE TABLE IF NOT EXISTS shop_order_items (', coupon_ddl + '  "CREATE TABLE IF NOT EXISTS shop_order_items (', "coupon DDL")
    migration = """// Coupon and gateway snapshot columns for databases created by earlier releases.
$db->exec("CREATE TABLE IF NOT EXISTS shop_coupons (
  id INT AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(50) NOT NULL,
  description VARCHAR(255) NOT NULL DEFAULT '',
  discount_type VARCHAR(10) NOT NULL DEFAULT 'percent',
  discount_value INT NOT NULL DEFAULT 0,
  min_order_cents INT NOT NULL DEFAULT 0,
  max_discount_cents INT NOT NULL DEFAULT 0,
  usage_limit INT NOT NULL DEFAULT 0,
  used_count INT NOT NULL DEFAULT 0,
  starts_at DATETIME NULL,
  expires_at DATETIME NULL,
  active TINYINT(1) NOT NULL DEFAULT 1,
  created_by INT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uniq_shop_coupon_code (code),
  INDEX idx_shop_coupon_active (active, expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci");
foreach ([
  'discount_cents' => 'INT NOT NULL DEFAULT 0 AFTER subtotal_cents',
  'coupon_code' => "VARCHAR(50) NOT NULL DEFAULT '' AFTER discount_cents",
  'zarinpal_sandbox' => 'TINYINT(1) NULL DEFAULT NULL AFTER card_hash',
  'zarinpal_currency' => 'VARCHAR(3) NULL AFTER zarinpal_sandbox',
  'zarinpal_merchant' => 'VARCHAR(64) NULL AFTER zarinpal_currency',
] as $shopColumn => $shopDefinition) {
  if (!column_exists('shop_orders', $shopColumn)) {
    $db->exec("ALTER TABLE shop_orders ADD COLUMN $shopColumn $shopDefinition");
  }
}

"""
    s = once(s, "// Der Notizzettel: Akkorde und Handschrift-Notizen", migration + "// Der Notizzettel: Akkorde und Handschrift-Notizen", "upgrade schema for coupons and gateway snapshots")
    s = once(s,
        "  'band_name' => 'گروه موسیقی ما',\n  'tagline' => 'نام گروه، لوگو و تصویر پس‌زمینه را در تنظیمات وارد کنید',\n  'bio' => 'به‌زودی معرفی گروه این‌جا نوشته می‌شود.',",
        "  'band_name' => 'فروشگاه موسیقی مادریگال',\n  'tagline' => 'خرید ساز، تجهیزات موسیقی و لوازم جانبی',\n  'bio' => 'فروشگاه تخصصی ساز و تجهیزات موسیقی؛ انتخاب، سفارش و پیگیری خرید در یک‌جا.',",
        "store branding defaults")
    cat_seed = """// Starter categories for the music store; no invented products or prices.
foreach ([
  ['سازهای ایرانی', 'iranian-instruments'],
  ['گیتار و سازهای زهی', 'guitars-and-strings'],
  ['سازهای کلاویه‌ای', 'keyboards'],
  ['تجهیزات صدا', 'audio-equipment'],
  ['لوازم جانبی', 'accessories'],
  ['کتاب و آموزش موسیقی', 'music-books'],
] as [$categoryName, $categorySlug]) {
  q('INSERT IGNORE INTO shop_categories (name, slug, description, sort) VALUES (?,?,?,?)',
    [$categoryName, $categorySlug, '', 0]);
}

"""
    s = once(s, "$defaults = [", cat_seed + "$defaults = [", "default store categories")
    write(rel, s)

def patch_shop():
    rel = "app/shop.php"
    s = read(rel)
    s = once(s, "function shop_cart_clear(): void {\n  unset($_SESSION['shop_cart']);\n}",
        "function shop_cart_clear(): void {\n  unset($_SESSION['shop_cart'], $_SESSION['shop_coupon_code']);\n}", "clear cart coupon session")
    old = """function shop_cart_totals(?array $zeilen = null): array {
  $zeilen ??= shop_cart_items();
  $subtotal = 0;
  foreach ($zeilen as $z) $subtotal += (int) $z['total_cents'];
  $shipping = (int) setting('shop_shipping_cents', '0');
  $freiAb = (int) setting('shop_free_shipping_from', '0');
  if ($subtotal <= 0 || ($freiAb > 0 && $subtotal >= $freiAb)) $shipping = 0;
  return [
    'subtotal_cents' => $subtotal,
    'shipping_cents' => $shipping,
    'total_cents' => $subtotal + $shipping,
  ];
}"""
    new = """function shop_coupon_code(): string {
  return strtoupper(trim((string) ($_SESSION['shop_coupon_code'] ?? '')));
}

function shop_coupon_validate(string $code, int $subtotal): array {
  $code = strtoupper(trim($code));
  if ($code === '') return ['ok' => false, 'message' => 'کد تخفیف را وارد کنید.'];
  $coupon = row('SELECT * FROM shop_coupons WHERE code = ? LIMIT 1', [$code]);
  if (!$coupon || (int) $coupon['active'] !== 1) {
    return ['ok' => false, 'message' => 'کد تخفیف معتبر نیست یا غیرفعال شده است.'];
  }
  $now = time();
  if (!empty($coupon['starts_at']) && strtotime((string) $coupon['starts_at']) > $now) {
    return ['ok' => false, 'message' => 'زمان استفاده از این کد هنوز شروع نشده است.'];
  }
  if (!empty($coupon['expires_at']) && strtotime((string) $coupon['expires_at']) < $now) {
    return ['ok' => false, 'message' => 'مهلت استفاده از این کد به پایان رسیده است.'];
  }
  $limit = (int) ($coupon['usage_limit'] ?? 0);
  if ($limit > 0 && (int) ($coupon['used_count'] ?? 0) >= $limit) {
    return ['ok' => false, 'message' => 'ظرفیت استفاده از این کد تخفیف تکمیل شده است.'];
  }
  if ($subtotal < (int) ($coupon['min_order_cents'] ?? 0)) {
    return ['ok' => false, 'message' => 'مبلغ سبد خرید به حداقل لازم برای این کد نمی‌رسد.'];
  }
  $value = max(0, (int) $coupon['discount_value']);
  if ($coupon['discount_type'] === 'percent') {
    $discount = (int) floor($subtotal * min(100, $value) / 100);
    $cap = (int) ($coupon['max_discount_cents'] ?? 0);
    if ($cap > 0) $discount = min($discount, $cap);
  } else {
    $discount = $value;
  }
  $discount = min($subtotal, max(0, $discount));
  if ($discount <= 0) return ['ok' => false, 'message' => 'این کد تخفیف تخفیفی ایجاد نمی‌کند.'];
  return ['ok' => true, 'coupon' => $coupon, 'discount_cents' => $discount];
}

function shop_coupon_apply_code(string $code): array {
  $items = shop_cart_items();
  if (!$items) return ['ok' => false, 'message' => 'سبد خرید خالی است.'];
  $subtotal = 0;
  foreach ($items as $item) $subtotal += (int) $item['total_cents'];
  $check = shop_coupon_validate($code, $subtotal);
  if (empty($check['ok'])) return $check;
  $_SESSION['shop_coupon_code'] = (string) $check['coupon']['code'];
  return ['ok' => true, 'message' => 'کد تخفیف با موفقیت اعمال شد.'];
}

function shop_cart_totals(?array $zeilen = null): array {
  $zeilen ??= shop_cart_items();
  $subtotal = 0;
  foreach ($zeilen as $z) $subtotal += (int) $z['total_cents'];
  $couponCode = shop_coupon_code();
  $couponId = 0;
  $discount = 0;
  if ($couponCode !== '') {
    $check = shop_coupon_validate($couponCode, $subtotal);
    if (!empty($check['ok'])) {
      $couponId = (int) $check['coupon']['id'];
      $discount = (int) $check['discount_cents'];
    } else {
      unset($_SESSION['shop_coupon_code']);
      $couponCode = '';
    }
  }
  $shipping = (int) setting('shop_shipping_cents', '0');
  $freeFrom = (int) setting('shop_free_shipping_from', '0');
  if ($subtotal <= 0 || ($freeFrom > 0 && $subtotal >= $freeFrom)) $shipping = 0;
  return [
    'subtotal_cents' => $subtotal,
    'discount_cents' => $discount,
    'coupon_code' => $couponCode,
    'coupon_id' => $couponId,
    'shipping_cents' => $shipping,
    'total_cents' => max(0, $subtotal - $discount) + $shipping,
  ];
}"""
    s = once(s, old, new, "coupon calculation functions")
    insert = """    q('INSERT INTO shop_orders
        (order_no, user_id, status, payment_status, subtotal_cents, shipping_cents, total_cents,
         customer_name, customer_email, customer_phone, shipping_address, notes)
       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)', [
      $no, (int) $user['id'], 'pending', 'unpaid',
      $summen['subtotal_cents'], $summen['shipping_cents'], $summen['total_cents'],"""
    insert_new = """    q('INSERT INTO shop_orders
        (order_no, user_id, status, payment_status, subtotal_cents, discount_cents, coupon_code,
         shipping_cents, total_cents, customer_name, customer_email, customer_phone, shipping_address, notes)
       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', [
      $no, (int) $user['id'], 'pending', 'unpaid',
      $summen['subtotal_cents'], $summen['discount_cents'], $summen['coupon_code'],
      $summen['shipping_cents'], $summen['total_cents'],"""
    s = once(s, insert, insert_new, "order creation stores discount")
    s = once(s,
        "    shop_order_event_add($orderId, 'pending', 'سفارش ثبت شد و در انتظار پرداخت است.', (int) $user['id'], true);",
        """    if ((int) $summen['coupon_id'] > 0) {
      $couponUpdate = $db->prepare('UPDATE shop_coupons SET used_count = used_count + 1
        WHERE id = ? AND active = 1 AND (usage_limit = 0 OR used_count < usage_limit)');
      $couponUpdate->execute([(int) $summen['coupon_id']]);
      if ($couponUpdate->rowCount() !== 1) {
        throw new RuntimeException('کد تخفیف در همین زمان به سقف استفاده رسیده است.');
      }
    }
    shop_order_event_add($orderId, 'pending', 'سفارش ثبت شد و در انتظار پرداخت است.', (int) $user['id'], true);""",
        "reserve coupon use")
    s = s.replace("return '/assets/shop/tshirt.svg';", "return '/assets/shop/music.svg';")
    s += """

/** Release a reserved coupon use exactly once when its order is cancelled. */
function shop_order_mark_payment_failed(int $orderId): bool {
  $db = $GLOBALS['db'];
  try {
    $db->beginTransaction();
    $order = row('SELECT payment_status, coupon_code FROM shop_orders WHERE id = ? FOR UPDATE', [$orderId]);
    if (!$order) { $db->rollBack(); return false; }
    if (!in_array((string) $order['payment_status'], ['paid', 'failed'], true)) {
      q("UPDATE shop_orders SET payment_status = 'failed', updated_at = NOW() WHERE id = ?", [$orderId]);
      $couponCode = trim((string) ($order['coupon_code'] ?? ''));
      if ($couponCode !== '') {
        q('UPDATE shop_coupons SET used_count = GREATEST(0, used_count - 1) WHERE code = ?', [$couponCode]);
      }
    }
    $db->commit();
    return true;
  } catch (Throwable $e) {
    if ($db->inTransaction()) $db->rollBack();
    error_log('Shop: failed payment could not release coupon reservation: ' . $e->getMessage());
    return false;
  }
}
"""
    write(rel, s)

def patch_routes():
    rel = "public/index.php"
    s = read(rel)
    anchor = "$method = $_SERVER['REQUEST_METHOD'] === 'HEAD' ? 'GET' : $_SERVER['REQUEST_METHOD'];"
    guard = """// Store-only installation: legacy band pages, contracts and instrument workflows are closed.
if ($path === '/') redirect('/shop');
$storeAllowed = $path === '/shop' || str_starts_with($path, '/shop/')
  || in_array($path, ['/login', '/register', '/logout', '/konto', '/passwort-vergessen',
    '/impressum', '/datenschutz', '/robots.txt', '/manifest.webmanifest', '/sw.js',
    '/service-worker.js'], true)
  || str_starts_with($path, '/konto/')
  || str_starts_with($path, '/passwort-reset')
  || str_starts_with($path, '/assets/')
  || str_starts_with($path, '/uploads/')
  || str_starts_with($path, '/thumb/')
  || str_starts_with($path, '/appicon/')
  || str_starts_with($path, '/intern/shop')
  || $path === '/intern/hilfe';
if (!$storeAllowed) redirect('/shop');
if (str_starts_with($path, '/intern') && !str_starts_with($path, '/intern/shop')
    && $path !== '/intern/hilfe') redirect('/shop');

"""
    s = once(s, anchor, guard + anchor, "store route allowlist")
    s = once(s,
        "if ($path === '/shop/cart' && $method === 'GET') {",
        """if ($path === '/shop/coupon/apply' && $method === 'POST') {
    $result = shop_coupon_apply_code((string) ($_POST['code'] ?? ''));
    flash((string) ($result['message'] ?? 'بررسی کد تخفیف ناموفق بود.'));
    redirect(shop_return_path((string) ($_POST['back'] ?? '/shop/cart'), '/shop/cart'));
  }
  if ($path === '/shop/coupon/remove' && $method === 'POST') {
    unset($_SESSION['shop_coupon_code']);
    flash('کد تخفیف از سبد خرید حذف شد.');
    redirect(shop_return_path((string) ($_POST['back'] ?? '/shop/cart'), '/shop/cart'));
  }

  if ($path === '/shop/cart' && $method === 'GET') {""",
        "coupon apply/remove routes")
    s = once(s,
        """q("UPDATE shop_orders SET payment_status = 'pending', authority = ?, updated_at = NOW() WHERE id = ?",
          [$zahlung['authority'], (int) $order['id']]);""",
        """q("UPDATE shop_orders SET payment_status = 'pending', authority = ?, zarinpal_sandbox = ?, zarinpal_currency = ?, zarinpal_merchant = ?, updated_at = NOW() WHERE id = ?",
          [$zahlung['authority'], (int) $zahlung['sandbox'], (string) $zahlung['currency'], (string) $zahlung['merchant'], (int) $order['id']]);""",
        "persist payment settings checkout")
    s = once(s,
        """q("UPDATE shop_orders SET payment_status = 'pending', authority = ?, updated_at = NOW() WHERE id = ?",
        [$zahlung['authority'], (int) $order['id']]);""",
        """q("UPDATE shop_orders SET payment_status = 'pending', authority = ?, zarinpal_sandbox = ?, zarinpal_currency = ?, zarinpal_merchant = ?, updated_at = NOW() WHERE id = ?",
        [$zahlung['authority'], (int) $zahlung['sandbox'], (string) $zahlung['currency'], (string) $zahlung['merchant'], (int) $order['id']]);""",
        "persist payment settings retry")
    old_verify = """    $check = zarinpal_verify($authority, (int) $order['total_cents']);
    if (!empty($check['ok'])) {
      shop_order_mark_paid($orderId, $authority, (string) $check['ref_id'],
        (string) ($check['card_pan'] ?? ''), (string) ($check['card_hash'] ?? ''));
      view('shop/verify', [
        'title' => t('shop_payment_result'),
        'order' => shop_order($orderId), 'ok' => true, 'message' => t('shop_payment_success'),
      ]);
    }
    q("UPDATE shop_orders SET payment_status = 'failed', updated_at = NOW() WHERE id = ?", [$orderId]);
    view('shop/verify', [
      'title' => t('shop_payment_result'),
      'order' => $order, 'ok' => false, 'message' => (string) ($check['message'] ?? t('shop_payment_failed')),
    ]);"""
    new_verify = """    $check = zarinpal_verify($authority, (int) $order['total_cents'], [
      'zarinpal_sandbox' => $order['zarinpal_sandbox'] ?? null,
      'zarinpal_currency' => $order['zarinpal_currency'] ?? null,
      'zarinpal_merchant' => $order['zarinpal_merchant'] ?? '',
    ]);
    if (!empty($check['ok'])) {
      $recorded = shop_order_mark_paid($orderId, $authority, (string) $check['ref_id'],
        (string) ($check['card_pan'] ?? ''), (string) ($check['card_hash'] ?? ''));
      if ($recorded) {
        view('shop/verify', [
          'title' => t('shop_payment_result'),
          'order' => shop_order($orderId), 'ok' => true, 'message' => t('shop_payment_success'),
        ]);
      }
      http_response_code(503);
      view('shop/verify', [
        'title' => t('shop_payment_result'),
        'order' => shop_order($orderId), 'ok' => false,
        'message' => 'درگاه پرداخت را تأیید کرده است، اما ثبت نهایی سفارش در پایگاه داده انجام نشد. پرداخت را دوباره انجام ندهید؛ صفحهٔ سفارش را بعداً بررسی کنید یا با پشتیبانی فروشگاه تماس بگیرید.',
      ]);
    }
    // A transient verification/API error is not proof of a declined payment.
    // Keep the order pending so this callback can be retried safely.
    view('shop/verify', [
      'title' => t('shop_payment_result'),
      'order' => $order, 'ok' => false, 'message' => (string) ($check['message'] ?? t('shop_payment_failed')),
    ]);"""
    s = once(s, old_verify, new_verify, "only show success after DB commit")
    s = once(s,
        """      if ($order['payment_status'] !== 'paid') {
        q("UPDATE shop_orders SET payment_status = 'failed', updated_at = NOW() WHERE id = ?", [$orderId]);
      }""",
        """      if ($order['payment_status'] !== 'paid') {
        shop_order_mark_payment_failed($orderId);
      }""",
        "release coupon reservation on cancelled callback")

    admin_routes = """    if ($path === '/intern/shop/coupons' && in_array($method, ['GET', 'POST'], true)) {
      require_admin();
      if ($method === 'POST') {
        $code = strtoupper(trim((string) ($_POST['code'] ?? '')));
        $code = preg_replace('~[^A-Z0-9_-]~', '', $code) ?? '';
        $type = in_array($_POST['discount_type'] ?? '', ['percent', 'fixed'], true)
          ? (string) $_POST['discount_type'] : 'percent';
        $value = max(0, (int) ($_POST['discount_value'] ?? 0));
        $minimum = max(0, (int) ($_POST['min_order'] ?? 0));
        $cap = max(0, (int) ($_POST['max_discount'] ?? 0));
        $limit = max(0, (int) ($_POST['usage_limit'] ?? 0));
        $toDate = static function (string $v): ?string {
          if ($v === '') return null;
          $time = strtotime($v);
          return $time === false ? null : date('Y-m-d H:i:s', $time);
        };
        if (strlen($code) < 3 || $value <= 0 || ($type === 'percent' && $value > 100)) {
          flash('کد باید حداقل ۳ نویسه و مقدار تخفیف معتبر داشته باشد؛ تخفیف درصدی حداکثر ۱۰۰ است.');
        } else {
          try {
            q('INSERT INTO shop_coupons
              (code, description, discount_type, discount_value, min_order_cents, max_discount_cents,
               usage_limit, starts_at, expires_at, active, created_by)
              VALUES (?,?,?,?,?,?,?,?,?,1,?)', [
                $code, trim((string) ($_POST['description'] ?? '')), $type, $value,
                $minimum, $cap, $limit, $toDate(trim((string) ($_POST['starts_at'] ?? ''))),
                $toDate(trim((string) ($_POST['expires_at'] ?? ''))), (int) $me['id'],
              ]);
            flash('کد تخفیف ساخته شد.');
          } catch (PDOException) {
            flash('این کد از قبل وجود دارد یا ذخیرهٔ آن ناموفق بود.');
          }
        }
        redirect('/intern/shop/coupons');
      }
      view('intern/shop/coupons', [
        'title' => 'کدهای تخفیف',
        'coupons' => rows('SELECT * FROM shop_coupons ORDER BY created_at DESC, id DESC'),
      ]);
    }
    if (preg_match('~^/intern/shop/coupons/([0-9]+)/toggle$~', $path, $couponMatch) && $method === 'POST') {
      require_admin();
      q('UPDATE shop_coupons SET active = IF(active = 1, 0, 1) WHERE id = ?', [(int) $couponMatch[1]]);
      flash('وضعیت کد تخفیف تغییر کرد.');
      redirect('/intern/shop/coupons');
    }
    if ($path === '/intern/shop/settings' && in_array($method, ['GET', 'POST'], true)) {
      require_admin();
      if ($method === 'POST') {
        set_setting('shop_zarinpal_sandbox', ($_POST['sandbox'] ?? '1') === '1' ? '1' : '0');
        set_setting('shop_zarinpal_sandbox_merchant', trim((string) ($_POST['sandbox_merchant'] ?? '')));
        set_setting('shop_zarinpal_merchant', trim((string) ($_POST['merchant'] ?? '')));
        $currency = in_array($_POST['currency'] ?? '', ['IRR', 'IRT'], true) ? (string) $_POST['currency'] : 'IRR';
        set_setting('shop_zarinpal_currency', $currency);
        set_setting('shop_shipping_cents', (string) max(0, (int) ($_POST['shipping'] ?? 0)));
        set_setting('shop_free_shipping_from', (string) max(0, (int) ($_POST['free_shipping_from'] ?? 0)));
        set_setting('shop_zarinpal_timeout', (string) max(5, min(120, (int) ($_POST['timeout'] ?? 30))));
        flash('تنظیمات فروشگاه ذخیره شد.');
        redirect('/intern/shop/settings');
      }
      view('intern/shop/settings', [
        'title' => 'تنظیمات فروشگاه و پرداخت',
        'sandbox' => setting('shop_zarinpal_sandbox', '1'),
        'sandboxMerchant' => setting('shop_zarinpal_sandbox_merchant', ''),
        'merchant' => setting('shop_zarinpal_merchant', ''),
        'currency' => setting('shop_zarinpal_currency', 'IRR'),
        'shipping' => setting('shop_shipping_cents', '0'),
        'freeShippingFrom' => setting('shop_free_shipping_from', '0'),
        'timeout' => setting('shop_zarinpal_timeout', '30'),
      ]);
    }

"""
    s = once(s, "    if ($path === '/intern/shop/kategorien') {", admin_routes + "    if ($path === '/intern/shop/kategorien') {", "coupon admin routes")
    write(rel, s)

def patch_views():
    rel = "app/views/_header.php"
    s = read(rel)
    notification = """    <?php if ($user): ?>
      <?php $unread = notifications_unread_count((int) $user['id']); ?>
      <a class="notif-bell <?= $unread > 0 ? 'has-unread' : '' ?>" href="/notifications"
         aria-label="<?= e(t('notifications')) ?>" title="<?= e(t('notifications')) ?>">
        🔔<?php if ($unread > 0): ?><span class="notif-count"><?= e(fa_digits((string) $unread)) ?></span><?php endif; ?>
      </a>
    <?php endif; ?>"""
    s = once(s, notification, "", "remove band notification bell")
    start = s.find("  <nav>")
    end = s.find("  </nav>", start)
    if start < 0 or end < 0:
        stop("Cannot find main navigation block.")
    end += len("  </nav>")
    nav = """  <nav>
    <a href="/shop" class="<?= str_starts_with($path, '/shop') ? 'active' : '' ?>">🛍️ فروشگاه</a>
    <?php if ($user): ?>
      <a href="/shop/orders" class="<?= str_starts_with($path, '/shop/orders') ? 'active' : '' ?>">📦 سفارش‌های من</a>
      <a href="/shop/tickets" class="<?= str_starts_with($path, '/shop/tickets') ? 'active' : '' ?>">💬 پشتیبانی</a>
      <?php if (is_customer($user)): ?><a href="/konto">👤 حساب کاربری</a><?php endif; ?>
      <?php if (($user['role'] ?? '') === 'admin'): ?>
        <a href="/intern/shop" class="<?= str_starts_with($path, '/intern/shop') ? 'active' : '' ?>">⚙️ مدیریت فروشگاه</a>
      <?php endif; ?>
      <form action="/logout" method="post"><?= csrf_field() ?><button class="nav-link-button">خروج (<?= e($user['name']) ?>)</button></form>
    <?php else: ?>
      <a href="/login">ورود</a><a href="/register">ثبت‌نام</a>
    <?php endif; ?>
    <a href="/shop/cart" class="<?= $path === '/shop/cart' ? 'active' : '' ?>">🛒 سبد خرید (<?= e(fa_digits((string) shop_cart_count())) ?>)</a>
  </nav>"""
    s = s[:start] + nav + s[end:]
    s = s.replace('<a class="brand" href="/">', '<a class="brand" href="/shop">')
    write(rel, s)

    rel = "app/views/shop/cart.php"
    s = read(rel)
    s = once(s, '    <aside class="card shop-summary">',
"""    <aside class="card shop-summary">
      <form method="post" action="/shop/coupon/apply" class="shop-coupon-form"><?= csrf_field() ?>
        <strong>کد تخفیف</strong>
        <div class="row-buttons">
          <input name="code" value="<?= e((string) ($totals['coupon_code'] ?? '')) ?>" placeholder="کد تخفیف" autocomplete="off">
          <input type="hidden" name="back" value="/shop/cart">
          <button class="btn btn-small">اعمال</button>
        </div>
      </form>
      <?php if (!empty($totals['coupon_code'])): ?>
        <form method="post" action="/shop/coupon/remove" class="small"><?= csrf_field() ?>
          <input type="hidden" name="back" value="/shop/cart">
          <button class="btn btn-ghost btn-small">حذف کد <?= e($totals['coupon_code']) ?></button>
        </form>
      <?php endif; ?>""", "cart coupon form")
    s = once(s, "        <div><dt><?= e(t('shop_shipping')) ?></dt>",
        "        <?php if ((int) ($totals['discount_cents'] ?? 0) > 0): ?><div><dt>تخفیف</dt><dd>− <?= e(fmt_money((int) $totals['discount_cents'])) ?></dd></div><?php endif; ?>\n        <div><dt><?= e(t('shop_shipping')) ?></dt>",
        "cart discount total")
    write(rel, s)

    rel = "app/views/shop/checkout.php"
    s = read(rel)
    s = once(s, '  <aside class="card shop-summary">',
"""  <aside class="card shop-summary">
    <form method="post" action="/shop/coupon/apply" class="shop-coupon-form"><?= csrf_field() ?>
      <strong>کد تخفیف</strong>
      <div class="row-buttons">
        <input name="code" value="<?= e((string) ($totals['coupon_code'] ?? '')) ?>" placeholder="کد تخفیف" autocomplete="off">
        <input type="hidden" name="back" value="/shop/checkout">
        <button class="btn btn-small">اعمال</button>
      </div>
    </form>
    <?php if (!empty($totals['coupon_code'])): ?>
      <form method="post" action="/shop/coupon/remove" class="small"><?= csrf_field() ?>
        <input type="hidden" name="back" value="/shop/checkout">
        <button class="btn btn-ghost btn-small">حذف کد <?= e($totals['coupon_code']) ?></button>
      </form>
    <?php endif; ?>""", "checkout coupon form")
    s = once(s, "      <div><dt><?= e(t('shop_shipping')) ?></dt>",
        "      <?php if ((int) ($totals['discount_cents'] ?? 0) > 0): ?><div><dt>تخفیف</dt><dd>− <?= e(fmt_money((int) $totals['discount_cents'])) ?></dd></div><?php endif; ?>\n      <div><dt><?= e(t('shop_shipping')) ?></dt>",
        "checkout discount total")
    write(rel, s)

    rel = "app/views/intern/shop/index.php"
    s = read(rel)
    s = once(s, '    <a class="btn btn-small" href="/intern/shop/kategorien">',
        '    <a class="btn btn-small" href="/intern/shop/coupons">🎟 کدهای تخفیف</a>\n    <a class="btn btn-small" href="/intern/shop/settings">⚙️ تنظیمات فروشگاه</a>\n    <a class="btn btn-small" href="/intern/shop/kategorien">',
        "admin dashboard links")
    write(rel, s)

    write("app/views/intern/shop/coupons.php", """<?php require BASE_DIR . '/app/views/_header.php'; ?>
<div class="page-head"><h1>🎟 مدیریت کدهای تخفیف</h1><a class="btn btn-ghost btn-small" href="/intern/shop">بازگشت</a></div>
<section class="card">
  <h2>ساخت کد جدید</h2>
  <form method="post" action="/intern/shop/coupons" class="form-grid"><?= csrf_field() ?>
    <label>کد تخفیف<input name="code" required minlength="3" maxlength="50" pattern="[A-Za-z0-9_-]+" placeholder="MUSIC20" dir="ltr"></label>
    <label>عنوان یا توضیح<input name="description" maxlength="255" placeholder="تخفیف خرید اول"></label>
    <label>نوع تخفیف<select name="discount_type"><option value="percent">درصدی</option><option value="fixed">مبلغ ثابت (تومان)</option></select></label>
    <label>مقدار تخفیف<input type="number" name="discount_value" min="1" required></label>
    <label>حداقل مبلغ سبد (تومان)<input type="number" name="min_order" min="0" value="0"></label>
    <label>سقف تخفیف (تومان؛ صفر = بدون سقف)<input type="number" name="max_discount" min="0" value="0"></label>
    <label>حداکثر دفعات استفاده (صفر = نامحدود)<input type="number" name="usage_limit" min="0" value="0"></label>
    <label>شروع اعتبار<input type="datetime-local" name="starts_at"></label>
    <label>پایان اعتبار<input type="datetime-local" name="expires_at"></label>
    <div class="span2"><button class="btn btn-primary">ساخت کد تخفیف</button></div>
  </form>
  <p class="muted small">کدها هنگام ثبت سفارش دوباره بررسی می‌شوند و مقدار تخفیف در سفارش ذخیره می‌شود.</p>
</section>
<section class="card">
  <h2>کدهای ساخته‌شده</h2>
  <?php if (!$coupons): ?><p class="muted">هنوز کد تخفیفی ساخته نشده است.</p><?php else: ?>
  <div class="table-wrap"><table class="shop-table">
    <thead><tr><th>کد</th><th>تخفیف</th><th>استفاده</th><th>انقضا</th><th>وضعیت</th><th></th></tr></thead><tbody>
    <?php foreach ($coupons as $coupon): ?><tr>
      <td><strong dir="ltr"><?= e($coupon['code']) ?></strong><div class="muted small"><?= e((string) $coupon['description']) ?></div></td>
      <td><?= $coupon['discount_type'] === 'percent' ? e(fa_digits((string) $coupon['discount_value'])) . '٪' : e(fmt_money((int) $coupon['discount_value'])) ?></td>
      <td><?= e(fa_digits((string) $coupon['used_count'])) ?><?= (int) $coupon['usage_limit'] > 0 ? ' / ' . e(fa_digits((string) $coupon['usage_limit'])) : ' / نامحدود' ?></td>
      <td><?= !empty($coupon['expires_at']) ? e(fmt_date(substr((string) $coupon['expires_at'], 0, 10))) : 'بدون انقضا' ?></td>
      <td><span class="badge <?= (int) $coupon['active'] ? 'status-aktiv' : 'status-abgewiesen' ?>"><?= (int) $coupon['active'] ? 'فعال' : 'غیرفعال' ?></span></td>
      <td><form method="post" action="/intern/shop/coupons/<?= (int) $coupon['id'] ?>/toggle"><?= csrf_field() ?><button class="btn btn-tiny"><?= (int) $coupon['active'] ? 'غیرفعال‌کردن' : 'فعال‌کردن' ?></button></form></td>
    </tr><?php endforeach; ?>
    </tbody></table></div><?php endif; ?>
</section>
<?php require BASE_DIR . '/app/views/_footer.php'; ?>
""")

    write("app/views/intern/shop/settings.php", """<?php require BASE_DIR . '/app/views/_header.php'; ?>
<div class="page-head"><h1>⚙️ تنظیمات فروشگاه و پرداخت</h1><a class="btn btn-ghost btn-small" href="/intern/shop">بازگشت</a></div>
<form method="post" action="/intern/shop/settings" class="card form-grid"><?= csrf_field() ?>
  <h2 class="span2">درگاه زرین‌پال</h2>
  <label>محیط پرداخت<select name="sandbox">
    <option value="1" <?= $sandbox === '1' ? 'selected' : '' ?>>آزمایشی (Sandbox)</option>
    <option value="0" <?= $sandbox === '0' ? 'selected' : '' ?>>واقعی (Production)</option>
  </select></label>
  <label>واحد پول<select name="currency">
    <option value="IRR" <?= $currency === 'IRR' ? 'selected' : '' ?>>ریال (تومان × ۱۰)</option>
    <option value="IRT" <?= $currency === 'IRT' ? 'selected' : '' ?>>تومان</option>
  </select></label>
  <label class="span2">مرچنت آزمایشی<input name="sandbox_merchant" value="<?= e($sandboxMerchant) ?>" autocomplete="off" dir="ltr"></label>
  <label class="span2">مرچنت واقعی<input name="merchant" value="<?= e($merchant) ?>" autocomplete="off" dir="ltr"></label>
  <label>مهلت ارتباط (ثانیه)<input type="number" name="timeout" min="5" max="120" value="<?= (int) $timeout ?>"></label>
  <p class="muted small span2">در حالت آزمایشی، ایجاد پرداخت و Verify هر دو به نشانی‌های Sandbox ارسال می‌شوند. موفقیت تنها پس از Verify معتبر و ثبت موفق سفارش نمایش داده می‌شود. محیط و مرچنت هر پرداخت همراه همان سفارش ذخیره می‌شود.</p>
  <h2 class="span2">ارسال سفارش</h2>
  <label>هزینه ارسال (تومان)<input type="number" name="shipping" min="0" value="<?= (int) $shipping ?>"></label>
  <label>ارسال رایگان از مبلغ (تومان؛ صفر = غیرفعال)<input type="number" name="free_shipping_from" min="0" value="<?= (int) $freeShippingFrom ?>"></label>
  <div class="span2"><button class="btn btn-primary">ذخیره تنظیمات</button></div>
</form>
<?php require BASE_DIR . '/app/views/_footer.php'; ?>
""")

def patch_css_assets():
    rel = "public/assets/style.css"
    s = read(rel)
    s += """

/* Final RTL pass for store and help content. Code and identifiers stay LTR. */
html[dir="rtl"] main,
html[dir="rtl"] main .help-content,
html[dir="rtl"] main .help-page,
html[dir="rtl"] main .help-article,
html[dir="rtl"] main .help-section,
html[dir="rtl"] main .help-body,
html[dir="rtl"] main .guide,
html[dir="rtl"] main .guide-content,
html[dir="rtl"] main .guide-step,
html[dir="rtl"] main .markdown-body {
  direction: rtl;
  text-align: right;
}
html[dir="rtl"] main p,
html[dir="rtl"] main li,
html[dir="rtl"] main h1,
html[dir="rtl"] main h2,
html[dir="rtl"] main h3,
html[dir="rtl"] main label { text-align: right; }
html[dir="rtl"] main .center,
html[dir="rtl"] main .text-center { text-align: center; }
html[dir="rtl"] main code,
html[dir="rtl"] main pre,
html[dir="rtl"] main .ltr,
html[dir="rtl"] main input[type="email"],
html[dir="rtl"] main input[type="url"],
html[dir="rtl"] main input[type="password"],
html[dir="rtl"] main input[type="number"] {
  direction: ltr;
  text-align: left;
  unicode-bidi: isolate;
}
.shop-coupon-form { display: grid; gap: .55rem; margin-bottom: .8rem; }
.shop-coupon-form .row-buttons { display: flex; flex-wrap: wrap; align-items: center; gap: .45rem; }
.shop-coupon-form input[name="code"] { min-width: 0; flex: 1 1 9rem; }
"""
    write(rel, s)
    write("public/assets/shop/music.svg", """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 480" role="img" aria-labelledby="title">
<title id="title">Music product</title>
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#f59e0b"/><stop offset="1" stop-color="#92400e"/></linearGradient></defs>
<rect width="640" height="480" rx="36" fill="#17120f"/>
<circle cx="320" cy="230" r="152" fill="#2a221c" stroke="#58402a" stroke-width="8"/>
<path d="M383 105v205a46 46 0 1 1-28-42V155l-110 25v161a46 46 0 1 1-28-42V158z" fill="url(#g)"/>
<path d="M135 405h370" stroke="#6b5540" stroke-width="8" stroke-linecap="round"/>
</svg>""")

def write_deployment():
    write("deploy/nginx/madrigaal.ir.conf", """server {
    listen 80;
    listen [::]:80;
    server_name madrigaal.ir www.madrigaal.ir;
    root /var/www/madrigaal.ir/public;
    index index.php;
    client_max_body_size 32m;

    # Private uploads and generated thumbnails are served through PHP, not from disk under public/.
    location ^~ /uploads/ { try_files $uri /index.php?$query_string; }
    location ^~ /thumb/ { try_files $uri /index.php?$query_string; }
    location ^~ /appicon/ { try_files $uri /index.php?$query_string; }

    location / {
        try_files $uri $uri/ /index.php?$query_string;
    }

    location ~ \\.php$ {
        try_files $uri =404;
        include snippets/fastcgi-php.conf;
        fastcgi_pass unix:/run/php/php8.3-fpm.sock;
        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
        fastcgi_read_timeout 120;
    }

    location ~* \\.(?:css|js|jpg|jpeg|png|gif|webp|svg|ico|woff2?)$ {
        expires 7d;
        add_header Cache-Control "public, max-age=604800";
        try_files $uri =404;
    }

    location ~ /\\. { deny all; }
}
""")
    write("INSTALL_FA.md", """# راهنمای نصب فروشگاه موسیقی مادریگال

## ساختار و Document Root
محتویات ZIP مستقیماً شامل app، data، bin، migrations، seed و public است. مسیر وب‌سرور باید فقط این باشد:

/var/www/madrigaal.ir/public

فایل‌های برنامه، تنظیمات و داده‌ها بیرون از public می‌مانند. این نسخه به htdocs، httpdocs یا فایل .htaccess نیاز ندارد.

## نیازمندی‌ها
PHP 8.1+، PHP-FPM، MariaDB/MySQL و افزونه‌های pdo_mysql، curl، mbstring، fileinfo، openssl و gd.

در اوبونتو/دبیان با PHP 8.3:

sudo apt update
sudo apt install nginx mariadb-server php8.3-fpm php8.3-mysql php8.3-curl php8.3-mbstring php8.3-gd php8.3-xml php8.3-zip certbot python3-certbot-nginx

## پایگاه داده
در MariaDB اجرا کنید و گذرواژه قوی انتخاب کنید:

CREATE DATABASE madrigaal CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'madrigaal'@'localhost' IDENTIFIED BY 'STRONG_PASSWORD';
GRANT ALL PRIVILEGES ON madrigaal.* TO 'madrigaal'@'localhost';
FLUSH PRIVILEGES;

## تنظیم برنامه
از ریشه پروژه:

cp app/config.example.php app/config.php

در app/config.php مقدارهای db_name و db_user را madrigaal بگذارید، db_pass را با گذرواژه واقعی جایگزین کنید. برای data_key این دستور را اجرا کرده و خروجی را در config قرار دهید:

php -r "echo bin2hex(random_bytes(32)), PHP_EOL;"

هرگز config.php را در Git یا پوشه public قرار ندهید.

## دسترسی نوشتن
sudo chown -R www-data:www-data data
sudo find data -type d -exec chmod 750 {} \\;
sudo find data -type f -exec chmod 640 {} \\;

## Nginx
فایل deploy/nginx/madrigaal.ir.conf را در sites-available قرار دهید، سپس:

sudo ln -s /etc/nginx/sites-available/madrigaal.ir.conf /etc/nginx/sites-enabled/madrigaal.ir.conf
sudo nginx -t
sudo systemctl reload nginx

اگر سوکت PHP نسخه دیگری است، fastcgi_pass را با خروجی ls /run/php/ هماهنگ کنید.

## SSL
پس از تنظیم DNS برای madrigaal.ir و www.madrigaal.ir:

sudo certbot --nginx -d madrigaal.ir -d www.madrigaal.ir
sudo certbot renew --dry-run

## شروع به کار
با باز کردن دامنه، جداول به‌صورت خودکار ایجاد می‌شوند. رمز اولیه مدیر در data/INITIAL-PASSWORD.txt نوشته می‌شود؛ پس از ورود، آن را فوراً تغییر دهید.

مدیریت فروشگاه: /intern/shop
مدیریت کد تخفیف: /intern/shop/coupons
تنظیمات زرین‌پال و ارسال: /intern/shop/settings
ثبت‌نام مشتری: /register
فروشگاه: /shop

حالت Sandbox پیش‌فرض فعال است. مرچنت آزمایشی و واقعی را جداگانه در تنظیمات وارد کنید. هر سفارش، محیط و مرچنتی را که هنگام ساخت Authority استفاده شده ذخیره می‌کند؛ تأیید آن با تغییر بعدی تنظیمات جابه‌جا نمی‌شود.
""")
    write("README.md", """# فروشگاه موسیقی مادریگال

نسخه فروشگاهی برنامه با رابط فارسی، ثبت‌نام مشتری، مدیریت محصولات و سفارش‌ها، کد تخفیف، درگاه زرین‌پال و استقرار Nginx.

برای نصب کامل، فایل INSTALL_FA.md را بخوانید. Document Root وب‌سرور باید public/ باشد؛ برنامه به htdocs و .htaccess نیاز ندارد.
""")
    write(".gitignore", """/app/config.php
/app/config.php.orig
/data/*
!/data/.gitkeep
/public/uploads/*
/public/cache/*
/build/
/dist/
*.log
.env
""")

def validate():
    required = [
        "public/index.php", "app/bootstrap.php", "app/config.example.php",
        "app/shop.php", "app/zarinpal.php", "app/schema.php",
        "public/assets/style.css", "public/assets/fonts/Vazirmatn-Regular.woff2",
        "deploy/nginx/madrigaal.ir.conf", "INSTALL_FA.md",
        "app/views/intern/shop/coupons.php", "app/views/intern/shop/settings.php"
    ]
    for name in required:
        if not (WORK / name).is_file():
            stop("Output file missing: " + name)
    for name in [".htaccess", "public/.htaccess", "index.php", "app/config.php", "app/config.php.orig"]:
        if (WORK / name).exists():
            stop("Sensitive or obsolete file included: " + name)
    pay = read("public/index.php")
    if "if ($recorded)" not in pay or "shop_order_mark_paid" not in pay:
        stop("Payment success check is missing.")
    zp = read("app/zarinpal.php")
    if "https://www.zarinpal.com/pg/StartPay/" not in zp:
        stop("Production Zarinpal URL was not fixed.")
    if "https://sandbox.zarinpal.com/pg/StartPay/" not in zp:
        stop("Sandbox Zarinpal URL missing.")
    if "function shop_coupon_apply_code" not in read("app/shop.php"):
        stop("Coupon logic missing.")
    if "function shop_order_mark_payment_failed" not in read("app/shop.php"):
        stop("Coupon reservation release is missing.")
    if "shop_order_mark_payment_failed($orderId)" not in pay:
        stop("Cancelled-payment coupon release is missing.")

def package():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=8) as z:
        for p in sorted(WORK.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(WORK).as_posix())
    with zipfile.ZipFile(OUT) as z:
        names = z.namelist()
        if "public/index.php" not in names or any(n.startswith("htdocs/") for n in names):
            stop("Final archive layout validation failed.")

def main():
    extract()
    normalize_paths()
    patch_config_example()
    patch_zarinpal()
    patch_schema()
    patch_shop()
    patch_routes()
    patch_views()
    patch_css_assets()
    write_deployment()
    write("VERSION", "3.0.0-madrigaal-store\n")
    validate()
    package()
    print("Built " + OUT.name + ", bytes=" + str(OUT.stat().st_size))
    print("Files=" + str(sum(1 for p in WORK.rglob("*") if p.is_file())))

if __name__ == "__main__":
    main()
