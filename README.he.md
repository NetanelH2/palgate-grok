<div dir="rtl">

# פתיחת שער PalGate דרך Grok

[English](README.md)

שרת MCP אישי וקטן עם כלי אחד, `open_gate`. אומרים ל-Grok לפתוח את השער, והוא נפתח דרך חשבון ה-PalGate שלכם.
כל אחד מקים עותק משלו, עם חשבון PalGate משלו, בחשבון Vercel חינמי משלו.

> **הכתובת היא מפתח.** מי שיש לו את הכתובת המלאה יכול לפתוח לכם את השער. לא לפרסם אותה, לא לשלוח ולא לצלם.
>
> זה פרויקט לא רשמי, בלי קשר ל-PalGate, והוא עלול להפסיק לעבוד אם PalGate ישנו משהו. להשתמש רק בשער שמותר לכם לפתוח, ועל אחריותכם.

## מה צריך

- שער שכבר נפתח לכם דרך האינטרנט מאפליקציית PalGate.
- ‏Python 3.10 ומעלה, ו-Node.js (בשביל Vercel CLI בגרסה 69.0.0 ומעלה).
- חשבון [Vercel](https://vercel.com).
- חשבון Grok שאפשר להוסיף בו Custom Connector.

אפשר לתת את התיקייה הזאת ל-AI שמריץ קוד במחשב, כמו Claude Code או Cursor, ולבקש ממנו לבצע את השלבים. אל תדביקו לו את תוכן `.env.local`.

## הקמה

מריצים את הפקודות בטרמינל, בתוך התיקייה. ב-Windows משתמשים ב-WSL.

**1. מקשרים את חשבון PalGate**

</div>

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install qrcode
python scripts/link_device.py
```

<div dir="rtl">

הסקריפט מציג קוד QR. באפליקציית PalGate פותחים תפריט (⋮) > Linked Devices > Link a Device וסורקים.
אם יש לכם כמה שערים, בוחרים אחד. הסקריפט יוצר מפתח אקראי (`MCP_SECRET`) ושומר הכל בקובץ `.env.local` במחשב שלכם.

**2. מעלים ל-Vercel במצב ניסיון**

</div>

```bash
npm install -g vercel@latest
vercel login
vercel link
grep -E '^(MCP_SECRET|PALGATE_|DRY_RUN)' .env.local | vercel env set --file - --environment production
vercel deploy --prod
```

<div dir="rtl">

`DRY_RUN=1` כבר מוגדר, ולכן השרת עונה אבל לא פותח את השער.

**3. מחברים ל-Grok**

פותחים את [grok.com/connectors](https://grok.com/connectors) > New Connector > Custom ומדביקים:

</div>

```
https://<your-project>.vercel.app/mcp/<MCP_SECRET>
```

<div dir="rtl">

במקום `<your-project>.vercel.app` שמים את כתובת ה-Production ש-Vercel הציג, ובמקום `<MCP_SECRET>` את הערך מ-`.env.local`.
מבקשים מ-Grok לפתוח את השער. הוא אמור לענות שזה היה ניסיון (dry run).

**4. מפעילים באמת**

</div>

```bash
vercel env set DRY_RUN=0 --environment production --force
vercel deploy --prod
```

<div dir="rtl">

בפעם הראשונה בודקים כשרואים את השער.

## להוסיף או להסיר מישהו

נותנים לכל אחד מפתח משלו, וכך אפשר להסיר אחד בלי לפגוע באחרים:

</div>

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
vercel env add MCP_SECRET_GUEST --environment production
vercel deploy --prod
```

<div dir="rtl">

כדי להסיר, מריצים `vercel env remove MCP_SECRET_GUEST --environment production` ומעלים שוב.

## בטיחות

- הכתובת דלפה? מגדירים `MCP_SECRET` חדש, מעלים שוב ומעדכנים את הכתובת ב-Grok.
- כדי לנתק את השרת לגמרי, מסירים אותו באפליקציית PalGate, תחת Linked Devices.
- הלוגים של Vercel כוללים את הכתובת עם המפתח, אז לא משתפים אותם.

## Grok אומר שנפתח, והשער לא זז

‏Grok יכול לומר שהצליח בלי לפנות לשרת. מחפשים `open_gate.result` בלוגים של הפרויקט ב-Vercel:

- אין שורה כזאת: Grok לא פנה לשרת. בודקים את החיבור ומבקשים שוב בשיחה חדשה.
- ‏`"ok": false`: ‏PalGate סירב, והסיבה כתובה בשורה.
- ‏`open_gate.dry_run`: מצב הניסיון עדיין דולק, או שלא העליתם שוב אחרי השינוי.

## רישיון

‏GPL-3.0, ראו [LICENSE](LICENSE). הקוד כולל את [pylgate](https://github.com/DonutByte/pylgate) באותו רישיון. אם מפיצים גרסה ששיניתם, גם היא צריכה להיות תחת GPL-3.0 ועם קוד המקור.

</div>
