// Extract inline <script> from the HTML and test core logic with Node
const fs = require('fs');
const html = fs.readFileSync(__dirname + '/trading-statement-analyzer.html', 'utf8');
const m = html.match(/<script>\r?\n([\s\S]*?)<\/script>\s*<\/body>/);
if (!m) { console.error('FAIL: could not extract script'); process.exit(1); }
const modObj = { exports: {} };
new Function('module', 'exports', m[1])(modObj, modObj.exports);
const L = modObj.exports;

let pass = 0, fail = 0;
function eq(name, got, want, tol){
  const ok = (typeof want === 'number' && typeof got === 'number')
    ? Math.abs(got - want) <= (tol ?? 1e-6)
    : got === want;
  if (ok) { pass++; }
  else { fail++; console.log('FAIL', name, '=> got', got, 'want', want); }
}

// ---- num() ----
eq('num $1,234.56', L.num('$1,234.56'), 1234.56);
eq('num (12.5)', L.num('(12.5)'), -12.5);
eq('num 1.234,56 EU', L.num('1.234,56'), 1234.56);
eq('num -0.005', L.num('-0.005'), -0.005);
eq('num empty', L.num(''), null);

// ---- parseDate ----
eq('date ISO', L.parseDate('2026-01-15 10:30:00'), Date.UTC(2026,0,15,10,30,0));
eq('date dd/mm/yyyy', L.parseDate('15/01/2026 10:30:00'), Date.UTC(2026,0,15,10,30,0));

// ---- Trading 212 ----
const t212csv = [
  ['Action','Time','ISIN','Ticker','Name','No. of shares','Price / share','Currency (Price / share)','Exchange rate','Result','Currency (Result)','Total','Currency (Total)','Withholding tax','Currency (Withholding tax)','Charge amount','Currency conversion fee','Currency (Currency conversion fee)'],
  ['Deposit','2026-01-01 09:00:00','','','','','','','','','','1000.00','EUR','','','','',''],
  ['Market buy','2026-01-02 10:00:00','US0378331005','AAPL','Apple','10','150.00','USD','1.08','','','1388.89','EUR','','','','2.10','EUR'],
  ['Market buy','2026-01-05 10:00:00','US0378331005','AAPL','Apple','5','160.00','USD','1.08','','','740.74','EUR','','','','1.05','EUR'],
  ['Market sell','2026-01-10 10:00:00','US0378331005','AAPL','Apple','8','170.00','USD','1.08','120.50','EUR','1259.26','EUR','','','','1.90','EUR'],
  ['Dividend (Ordinary)','2026-01-15 10:00:00','US0378331005','AAPL','Apple','','','','','','','3.20','EUR','0.48','EUR','','',''],
  ['Interest on cash','2026-02-01 10:00:00','','','','','','','','','','0.55','EUR','','','','',''],
  ['Withdrawal','2026-03-01 10:00:00','','','','','','','','','','200.00','EUR','','','','',''],
];
let r = L.parseGeneric(t212csv, 'x.csv');
eq('t212 format', r.format, 't212');
eq('t212 txn count', r.txns.length, 7);
let st = L.computeStats(r.txns);
let a = st.accounts.find(x=>x.platform==='Trading 212');
eq('t212 deposits', a.deposits, 1000);
eq('t212 withdrawals', a.withdrawals, 200);
eq('t212 buyValue', a.buyValue, 1388.89+740.74, 0.01);
eq('t212 sellValue', a.sellValue, 1259.26, 0.01);
eq('t212 realized', a.realized, 120.50, 0.01);
eq('t212 dividends', a.dividends, 3.20, 0.01);
eq('t212 interest', a.interest, 0.55, 0.01);
eq('t212 fees', a.fees, 2.10+1.05+1.90+0.48, 0.01);
let s = st.symbols.find(x=>x.symbol==='AAPL');
eq('t212 AAPL buyCount', s.buyCount, 2);
eq('t212 AAPL buyQty', s.buyQty, 15);
eq('t212 AAPL avgBuy', s.avgBuy, (1388.89+740.74)/15, 0.01);
eq('t212 AAPL minBuy', s.minBuy, 150);
eq('t212 AAPL maxBuy', s.maxBuy, 160);
eq('t212 AAPL minSell', s.minSell, 170);
eq('t212 AAPL holdQty', s.holdQty, 7);
eq('t212 AAPL avgHold', s.avgHold, (1388.89+740.74)/15, 0.01);
eq('t212 AAPL realized (provided)', s.realized, 120.50, 0.01);

// ---- Revolut invest ----
const revcsv = [
  ['Date','Ticker','Type','Quantity','Price per share','Total Amount','Currency','FX Rate'],
  ['2026-01-03T10:00:00.000Z','TSLA','BUY - MARKET','2','$200.00','$400.00','USD','1.09'],
  ['2026-02-03T10:00:00.000Z','TSLA','SELL - MARKET','1','$250.00','$250.00','USD','1.09'],
  ['2026-01-01T09:00:00.000Z','','CASH TOP-UP','','','$500.00','USD',''],
  ['2026-04-01T09:00:00.000Z','','CUSTODY FEE','','','$0.12','USD',''],
];
r = L.parseGeneric(revcsv, 'rev.csv');
eq('rev format', r.format, 'revolut');
st = L.computeStats(r.txns);
a = st.accounts.find(x=>x.platform==='Revolut');
eq('rev deposits', a.deposits, 500);
eq('rev fees', a.fees, 0.12, 0.001);
s = st.symbols.find(x=>x.symbol==='TSLA');
eq('rev TSLA avgBuy', s.avgBuy, 200);
eq('rev TSLA computed realized', s.realized, 250 - 200, 0.01);
eq('rev TSLA holdQty', s.holdQty, 1);
eq('rev TSLA avgHold', s.avgHold, 200, 0.01);

// ---- Crypto.com ----
const ccsv = [
  ['Timestamp (UTC)','Transaction Description','Currency','Amount','To Currency','To Amount','Native Currency','Native Amount','Native Amount (in USD)','Transaction Kind','Transaction Hash'],
  ['2026-01-01 10:00:00','EUR -> BTC','EUR','-100','BTC','0.002','EUR','-100','-108','viban_purchase',''],
  ['2026-01-05 10:00:00','Buy BTC','BTC','0.001','','','EUR','52','56','crypto_purchase',''],
  ['2026-02-01 10:00:00','BTC -> EUR','BTC','-0.0015','EUR','90','EUR','90','97','crypto_viban_exchange',''],
  ['2026-01-01 09:00:00','Deposit','EUR','500','','','EUR','500','540','viban_deposit',''],
  ['2026-03-01 09:00:00','Withdraw BTC','BTC','-0.001','','','EUR','55','59','crypto_withdrawal',''],
  ['2026-01-20 09:00:00','CRO Stake Rewards','CRO','5','','','EUR','0.40','0.43','crypto_earn_interest_paid',''],
];
r = L.parseGeneric(ccsv, 'cc.csv');
eq('cc format', r.format, 'cryptocom');
st = L.computeStats(r.txns);
a = st.accounts.find(x=>x.platform==='Crypto.com');
eq('cc deposits', a.deposits, 500);
eq('cc buys', a.buyCount, 2);
eq('cc interest', a.interest, 0.40, 0.01);
s = st.symbols.find(x=>x.symbol==='BTC');
eq('cc BTC buyQty', s.buyQty, 0.003, 1e-9);
eq('cc BTC avgBuy', s.avgBuy, 152/0.003, 0.01);
eq('cc BTC minBuy', s.minBuy, 100/0.002, 0.01);
eq('cc BTC maxBuy', s.maxBuy, 52/0.001, 0.01);
eq('cc BTC realized', s.realized, 90 - (152/0.003)*0.0015, 0.01);
// withdrawal of 0.001 is now a transfer_out (unmatched here): holdings drop, NO loss booked
eq('cc BTC holdQty', s.holdQty, 0.0005, 1e-9);
eq('cc BTC avgHold unchanged', s.avgHold, 152/0.003, 0.01);
eq('cc transfer listed', st.transfers.length, 1);
eq('cc transfer unmatched-out', st.transfers[0].status, 'unmatched-out');
eq('cc transfer carried cost', st.transfers[0].carried, (152/0.003)*0.001, 0.01);

// ---- Coinbase (with preamble) ----
const cbcsv = [
  ['Transactions'],
  ['User','abc,def'],
  [''],
  ['Timestamp','Transaction Type','Asset','Quantity Transacted','Spot Price Currency','Spot Price at Transaction','Subtotal','Total (inclusive of fees and/or spread)','Fees and/or Spread','Notes'],
  ['2026-01-02T10:00:00Z','Buy','ETH','0.5','EUR','2000.00','1000.00','1014.90','14.90','Bought 0.5 ETH'],
  ['2026-02-02T10:00:00Z','Sell','ETH','0.2','EUR','2500.00','500.00','492.55','7.45','Sold 0.2 ETH'],
  ['2026-01-01T10:00:00Z','Deposit','EUR','300','EUR','1.00','300.00','300.00','0.00',''],
  ['2026-03-01T10:00:00Z','Staking Income','ETH','0.001','EUR','2400','2.40','2.40','0',''],
  ['2026-03-05T10:00:00Z','Send','ETH','0.1','EUR','2450','245','245','0',''],
];
r = L.parseGeneric(cbcsv, 'cb.csv');
eq('cb format', r.format, 'coinbase');
st = L.computeStats(r.txns);
a = st.accounts.find(x=>x.platform==='Coinbase');
eq('cb deposits', a.deposits, 300);
eq('cb fees', a.fees, 14.90+7.45, 0.01);
s = st.symbols.find(x=>x.symbol==='ETH');
eq('cb ETH avgBuy', s.avgBuy, 2000, 0.01);
eq('cb ETH realized', s.realized, 500 - 0.2*2000, 0.01);
// Send is now a transfer_out: 0.5 - 0.2 sold - 0.1 sent = 0.2 held, no extra loss
eq('cb ETH holdQty', s.holdQty, 0.2, 1e-9);
eq('cb transfer listed', st.transfers.length, 1);

// ---- Delta ----
const dcsv = [
  ['Date','Type','Exchange','Base amount','Base currency','Quote amount','Quote currency','Fee','Fee currency','Notes'],
  ['2026-01-01 10:00','BUY','Binance','100','ADA','50','EUR','0.10','EUR',''],
  ['2026-02-01 10:00','SELL','Binance','40','ADA','30','EUR','0.06','EUR',''],
  ['2026-01-01 09:00','DEPOSIT','Bank','','','200','EUR','','',''],
];
r = L.parseGeneric(dcsv, 'delta.csv');
eq('delta format', r.format, 'delta');
st = L.computeStats(r.txns);
s = st.symbols.find(x=>x.symbol==='ADA');
eq('delta ADA avgBuy', s.avgBuy, 0.5);
eq('delta ADA avgSell', s.avgSell, 0.75);
eq('delta ADA realized', s.realized, 30 - 40*0.5, 0.01);
eq('delta ADA fees', s.fees, 0.16, 0.001);
a = st.accounts.find(x=>x.platform==='Delta');
eq('delta deposits', a.deposits, 200);

// ---- eToro closed positions + activity ----
const ecl = [
  ['Position ID','Action','Amount','Units','Open Date','Close Date','Leverage','Spread','Profit','Open Rate','Close Rate','Take profit rate','Stop lose rate','Rollover Fees and Dividends','Copied From','Type','ISIN','Notes'],
  ['111','Buy AAPL/Apple Inc','500.00','3.3333','02/01/2026 10:00:00','10/02/2026 14:00:00','1','1.20','45.50','150.00','163.65','0','0','0','','Stocks','US0378331005',''],
  ['222','Sell TSLA/Tesla Motors','300.00','1.5','05/01/2026 10:00:00','20/01/2026 14:00:00','1','0.80','-12.30','200.00','208.20','0','0','0','','Stocks','',''],
];
let rc = L.parseEtoroClosed(ecl.slice(1), ecl[0]);
eq('etoro closed txns', rc.txns.length, 4);
const eact = [
  ['Date','Account Balance','Type','Details','Position ID','Amount','Realized Equity Change','Realized Equity','Balance','Units','NWA (%)'],
  ['01/01/2026 09:00:00','0','Deposit','','','1000.00','','','1000','',''],
  ['02/01/2026 10:00:00','1000','Open Position','AAPL/USD','111','500.00','','','','3.3333',''],
  ['06/01/2026 10:00:00','500','Open Position','MSFT/USD','333','250.00','','','','0.625',''],
  ['01/03/2026 10:00:00','','Withdraw Request','','','150.00','','','','',''],
  ['01/03/2026 10:00:00','','Withdraw Fee','','','5.00','','','','',''],
];
let ra = L.parseEtoroActivity(eact.slice(1), eact[0], rc.posIds);
eq('etoro activity txns', ra.txns.length, 4);
st = L.computeStats(rc.txns.concat(ra.txns));
a = st.accounts.find(x=>x.platform==='eToro');
eq('etoro deposits', a.deposits, 1000);
eq('etoro withdrawals', a.withdrawals, 150);
eq('etoro fees', a.fees, 5);
eq('etoro spreads', a.spreads, 2.0, 0.001);
eq('etoro realized', a.realized, 45.50-12.30, 0.01);
s = st.symbols.find(x=>x.symbol==='AAPL');
eq('etoro AAPL minBuy', s.minBuy, 150);
eq('etoro AAPL maxSell', s.maxSell, 163.65);
eq('etoro AAPL realized', s.realized, 45.50, 0.01);
let ms = st.symbols.find(x=>x.symbol==='MSFT');
eq('etoro MSFT open buy avg', ms.avgBuy, 400, 0.01);
eq('etoro MSFT holdQty', ms.holdQty, 0.625, 1e-9);
let ts = st.symbols.find(x=>x.symbol==='TSLA');
eq('etoro TSLA (short) realized', ts.realized, -12.30, 0.01);

// ---- Revolut crypto statement (old format) ----
const rvc = [
  ['Type','Product','Started Date','Completed Date','Description','Amount','Currency','Fiat amount','Fiat amount (inc. fees)','Fee','Base currency','State','Balance'],
  ['EXCHANGE','Current','2026-01-02 10:00:00','2026-01-02 10:00:01','Exchanged to BTC','0.005','BTC','120.00','121.50','1.50','EUR','COMPLETED','0.005'],
  ['EXCHANGE','Current','2026-02-02 10:00:00','2026-02-02 10:00:01','Exchanged to EUR','-0.002','BTC','55.00','54.40','0.60','EUR','COMPLETED','0.003'],
  ['TOPUP','Current','2026-01-01 09:00:00','2026-01-01 09:00:01','Top-Up by *1234','300.00','EUR','300.00','300.00','0.00','EUR','COMPLETED','300'],
];
r = L.parseGeneric(rvc, 'rvc.csv');
eq('revcrypto format', r.format, 'revolut-crypto');
st = L.computeStats(r.txns);
s = st.symbols.find(x=>x.symbol==='BTC');
eq('revcrypto BTC buy avg', s.avgBuy, 120/0.005, 0.01);
eq('revcrypto BTC realized', s.realized, 55 - (120/0.005)*0.002, 0.01);
a = st.accounts.find(x=>x.platform==='Revolut');
eq('revcrypto deposits', a.deposits, 300);
eq('revcrypto fees', a.fees, 2.10, 0.001);

// ---- Revolut crypto statement (new format: Symbol,Type,Quantity,Price,Value,Fees,Date) ----
const rvc2 = [
  ['Symbol','Type','Quantity','Price','Value','Fees','Date'],
  ['XRP','Buy','100','€0.52','€52.00','€0.78','2026-01-10 09:15:00'],
  ['XRP','Sell','40','€0.61','€24.40','€0.37','2026-02-10 09:15:00'],
  ['XRP','Receive','200','€0.55','€110.00','€0.00','2026-03-10 09:15:00'],
  ['XRP','Send','30','€0.58','€17.40','€0.00','2026-04-10 09:15:00'],
  ['BTC','Staking Reward','0.0001','€60000','€6.00','€0.00','2026-03-15 09:15:00'],
];
r = L.parseGeneric(rvc2, 'rv2.csv');
eq('rvc2 format', r.format, 'revolut-crypto2');
eq('rvc2 txns', r.txns.length, 5);
st = L.computeStats(r.txns);
s = st.symbols.find(x=>x.symbol==='XRP');
eq('rvc2 XRP avgBuy', s.avgBuy, 0.52, 0.001);
eq('rvc2 XRP buyCount', s.buyCount, 1);
eq('rvc2 XRP realized', s.realized, 24.40 - 40*0.52, 0.01);
// receive (unmatched) at statement value 110 for 200 => holdings 60+200-30
eq('rvc2 XRP holdQty', s.holdQty, 230, 1e-9);
eq('rvc2 currency detected', s.currency, 'EUR');
a = st.accounts.find(x=>x.platform==='Revolut');
eq('rvc2 fees', a.fees, 0.78+0.37, 0.001);
eq('rvc2 interest', a.interest, 6.00, 0.01);
eq('rvc2 transfers listed', st.transfers.length, 2);

// ---- Cross-wallet transfer tracing: Crypto.com -> Revolut ----
const ccX = [
  ['Timestamp (UTC)','Transaction Description','Currency','Amount','To Currency','To Amount','Native Currency','Native Amount','Native Amount (in USD)','Transaction Kind','Transaction Hash'],
  ['2026-01-01 10:00:00','EUR -> BTC','EUR','-100','BTC','0.002','EUR','-100','-108','viban_purchase',''],
  ['2026-03-01 09:00:00','Withdraw BTC','BTC','-0.001','','','EUR','55','59','crypto_withdrawal','0xabc'],
];
const rvX = [
  ['Type','Product','Started Date','Completed Date','Description','Amount','Currency','Fiat amount','Fiat amount (inc. fees)','Fee','Base currency','State','Balance'],
  ['TRANSFER','Current','2026-03-02 11:00:00','2026-03-02 11:00:01','Received BTC','0.00095','BTC','52.00','52.00','0.00','EUR','COMPLETED','0.00095'],
  ['EXCHANGE','Current','2026-04-01 10:00:00','2026-04-01 10:00:01','Exchanged to EUR','-0.0005','BTC','30.00','29.70','0.30','EUR','COMPLETED','0.00045'],
];
const rx1 = L.parseGeneric(ccX, 'cc.csv');
const rx2 = L.parseGeneric(rvX, 'rv.csv');
st = L.computeStats(rx1.txns.concat(rx2.txns));
eq('xfer count', st.transfers.length, 1);
eq('xfer matched', st.transfers[0].status, 'matched');
eq('xfer from', st.transfers[0].from, 'Crypto.com');
eq('xfer to', st.transfers[0].to, 'Revolut');
eq('xfer network fee units', st.transfers[0].feeUnits, 0.00005, 1e-9);
// avg cost at source = 100/0.002 = 50000 EUR/BTC; carried for 0.001 BTC = 50 EUR
eq('xfer carried cost', st.transfers[0].carried, 50, 0.001);
// source: 0.001 BTC left at 50000 avg, NO realized loss
let ccb = st.symbols.find(x=>x.platform==='Crypto.com' && x.symbol==='BTC');
eq('xfer source holdQty', ccb.holdQty, 0.001, 1e-9);
eq('xfer source avgHold', ccb.avgHold, 50000, 0.01);
eq('xfer source no P&L', ccb.realized, null);
// destination: 0.00095 BTC at carried cost 50 EUR => avg 52631.58, NOT day-of-transfer value (54736)
let rvb = st.symbols.find(x=>x.platform==='Revolut' && x.symbol==='BTC');
eq('xfer dest realized vs carried basis', rvb.realized, 30 - (50/0.00095)*0.0005, 0.01);
eq('xfer dest holdQty', rvb.holdQty, 0.00045, 1e-9);
eq('xfer dest avgHold', rvb.avgHold, 50/0.00095, 0.01);
// dest buy stats must NOT count the transfer as a purchase
eq('xfer dest buyCount', rvb.buyCount, 0);

// unmatched transfer_in falls back to statement value
st = L.computeStats(rx2.txns);
rvb = st.symbols.find(x=>x.symbol==='BTC');
eq('unmatched-in valued at statement', rvb.avgHold !== null && Math.abs(rvb.avgHold - 52/0.00095) < 0.01, true);
eq('unmatched-in status', st.transfers[0].status, 'unmatched-in');

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
