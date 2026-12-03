"use client";

import { translateSimulation } from "./simulation-urdu";

import { useEffect, useSyncExternalStore } from "react";

type Locale = "en" | "ur";
const languageEvent = "bizsim-language";
const copy: Record<string, string> = {
  "Build it": "کاروبار آزمائیں",
  "before you": "اس سے پہلے",
  "bet on it.": "کہ سرمایہ لگائیں۔",
  "Run your business idea through 30 simulated days. See what happens to your cash, stock, and sales before you invest.": "اپنے کاروباری خیال کو تیس فرضی دنوں تک آزمائیں۔ سرمایہ لگانے سے پہلے نقدی، اسٹاک اور فروخت کا جائزہ لیں۔",
  "Try your idea": "اپنا خیال آزمائیں",
  "Try the demo": "ڈیمو آزمائیں",
  "Demo business": "نمونہ کاروبار",
  "Product business": "مصنوعات کا کاروبار",
  "Service business": "خدمات کا کاروبار",
  "Karachi Clothing Studio": "کراچی کلاتھنگ اسٹوڈیو",
  "Freelance Design Studio": "فری لانس ڈیزائن اسٹوڈیو",
  "Karachi, Pakistan": "کراچی، پاکستان",
  "What would": "آپ کیا",
  "you build?": "بنانا چاہیں گے؟",
  "Tell us what you want to sell, who would buy it, and where you would operate.": "بتائیں کہ آپ کیا بیچیں گے، خریدار کون ہوں گے اور کاروبار کہاں ہوگا۔",
  "Your business idea": "آپ کا کاروباری خیال",
  "Try the design studio": "ڈیزائن اسٹوڈیو آزمائیں",
  "Check my idea": "خیال کا جائزہ لیں",
  "Build my blueprint": "کاروباری خاکہ بنائیں",
  "Checking…": "جائزہ جاری ہے…",
  "Start simulation": "سمولیشن شروع کریں",
  "What is the business name?": "کاروبار کا نام کیا ہے؟",
  "Where will it operate?": "کاروبار کہاں ہوگا؟",
  "Who will buy from you?": "آپ کے خریدار کون ہوں گے؟",
  "Workspace": "ورک اسپیس", "Activity": "سرگرمی", "Timeline": "ٹائم لائن", "Review": "جائزہ",
  "Simulation": "سمولیشن", "Workbench": "ورک بینچ", "Business simulation": "کاروباری سمولیشن",
  "Clothing studio": "کلاتھنگ اسٹوڈیو", "Design studio": "ڈیزائن اسٹوڈیو",
  "Run live": "مسلسل چلائیں", "Pause run": "روکیں", "Run complete": "سمولیشن مکمل",
  "Working…": "عمل جاری ہے…", "Simulate day {day}": "دن {day} چلائیں", "Day {day}": "دن {day}",
  "Day {day} of {total}": "دن {day} از {total}", "{count} days": "{count} دن",
  "Run balances": "کاروباری بیلنس", "Cash on hand": "دستیاب نقدی", "Available balance": "دستیاب بیلنس",
  "Revenue": "آمدنی", "Total recognised sales": "کل درج شدہ فروخت",
  "Inventory": "اسٹاک", "Stock on hand": "موجودہ اسٹاک", "Capacity": "گنجائش", "Hours remaining": "باقی گھنٹے",
  "Receivables": "وصول طلب رقم", "Outstanding client payments": "کلائنٹس سے بقایا ادائیگیاں",
  "Awaiting courier payout": "کوریئر ادائیگی باقی", "Net profit to date": "اب تک خالص منافع",
  "Business cutaway": "کاروبار کا اندرونی منظر", "Explore the four workspaces in your studio.": "اپنے اسٹوڈیو کے چار حصے دیکھیں۔",
  "Tour": "دورہ", "Lite view": "سادہ منظر", "3D view": "تھری ڈی منظر",
  "Studio overview": "اسٹوڈیو کا جائزہ", "Floor plan": "منزل کا خاکہ",
  "Business Floor": "کاروباری حصہ", "Ledger Room": "حساب کا کمرہ", "Market Room": "مارکیٹ کا کمرہ", "Mentor Office": "مشیر کا دفتر",
  "Ledger": "حساب", "Agent log": "ایجنٹ لاگ", "Run timeline": "سمولیشن ٹائم لائن",
  "Day {day} · Recorded transactions": "دن {day} · درج شدہ لین دین",
  "{day} of {total} days simulated": "{total} میں سے {day} دن مکمل",
  "Decision": "فیصلہ", "Daily paid ads budget (PKR)": "روزانہ اشتہاری بجٹ (روپے)",
  "Save decision": "فیصلہ محفوظ کریں", "Try a high-spend strategy": "زیادہ خرچ والی حکمت عملی آزمائیں",
  "Decision replay": "فیصلہ دوبارہ آزمائیں", "Compare a different choice with this run.": "اس سمولیشن کا کسی دوسرے فیصلے سے موازنہ کریں۔",
  "Past decision": "پچھلا فیصلہ", "Alternative budget (PKR)": "متبادل بجٹ (روپے)",
  "Compare runs": "موازنہ کریں", "Replaying…": "دوبارہ چل رہا ہے…",
  "Save a decision and simulate its day to unlock replay.": "فیصلہ محفوظ کریں اور اس کا دن چلائیں تاکہ دوبارہ آزما سکیں۔",
  "Viability report": "کاروباری امکانات کی رپورٹ", "Run stress test": "دباؤ کا ٹیسٹ چلائیں",
  "Save PDF": "پی ڈی ایف محفوظ کریں", "Viability score": "کاروباری امکانات کا سکور",
  "Financial results": "مالی نتائج", "Metric": "پیمانہ", "Original": "اصل", "Replay": "دوبارہ آزمائش", "Change": "فرق",
  "Cash movement": "نقدی کی آمد و رفت", "Accrued revenue": "درج شدہ آمدنی", "Recorded event": "درج شدہ واقعہ",
  "No transactions yet": "ابھی کوئی لین دین نہیں", "Simulate day 1 to record the first entries.": "ابتدائی اندراجات کے لیے پہلا دن چلائیں۔",
  "Available cash": "دستیاب نقدی", "Expenses": "اخراجات", "Net profit": "خالص منافع",
  "Inventory (units)": "اسٹاک (تعداد)", "Capacity (hours)": "گنجائش (گھنٹے)", "Payables": "واجب الادا رقم", "Debt": "قرض",
  "Starting capital": "ابتدائی سرمایہ", "Net margin": "خالص مارجن", "Chance of profit": "منافع کا امکان",
  "Median ending cash": "اختتامی نقدی کی درمیانی قدر", "Worst ending cash": "سب سے کم اختتامی نقدی",
  "Median runway": "نقدی چلنے کی درمیانی مدت", "Median break-even day": "لاگت پوری ہونے کا درمیانی دن",
  "Not reached": "حاصل نہیں ہوا", "No revenue": "کوئی آمدنی نہیں", "How the score is calculated": "سکور کیسے نکالا گیا",
  "Risks": "خطرات", "What to test next": "اگلی آزمائش", "Lessons": "اسباق",
  "Replay market events": "دوبارہ آزمائش کے مارکیٹ واقعات", "recorded": "درج شدہ", "generated": "نیا",
  "Simulated, not a prediction.": "یہ سمولیشن ہے، پیش گوئی نہیں۔",
};

export function readLocale(): Locale {
  if (typeof window === "undefined") return "en";
  return window.localStorage.getItem("bizsim-locale") === "ur" ? "ur" : "en";
}

function subscribe(callback: () => void) {
  window.addEventListener(languageEvent, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(languageEvent, callback);
    window.removeEventListener("storage", callback);
  };
}

export function useLanguage() {
  const locale = useSyncExternalStore(subscribe, readLocale, () => "en" as Locale);
  const tr = (key: string, values: Record<string, string | number> = {}) =>
    (locale === "ur" ? copy[key] ?? translateSimulation(key) : key).replace(/\{(\w+)\}/g, (token, name: string) =>
      name in values ? String(values[name]) : token);
  return { tr, locale };
}

export function LanguageToggle() {
  const { locale } = useLanguage();
  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = locale === "ur" ? "rtl" : "ltr";
  }, [locale]);
  return <button className="quiet-button language-toggle" type="button" aria-label={locale === "ur" ? "EN — Switch to English" : "اردو — Switch to Urdu"}
    onClick={() => {
      window.localStorage.setItem("bizsim-locale", locale === "ur" ? "en" : "ur");
      window.dispatchEvent(new Event(languageEvent));
    }}>{locale === "ur" ? "EN" : "اردو"}</button>;
}
