# بوت SUBAH STUDIO — تاجر السبح

بوت ديسكورد خاص بسيرفر «تاجر السبح». أمر واحد `/setup-server` يبني السيرفر كاملاً:
10 رتب بألوان الهوية، 6 تصنيفات، وكل القنوات (واحة، برّ، سوق، فعاليات، دعم، إدارة مخفية)
بصلاحياتها، وينشر القوانين ولوحة التذاكر.

## المزايا
- `/setup-server` — إنشاء الرتب والقنوات (آمن للتكرار، ما يكرر الموجود)
- ترحيب تلقائي بالعضو الجديد + رتبة «🌴 عضو الواحة» + سجل دخول/خروج
- تذاكر بأزرار: دعم عام، بلاغ عن لاعب، تقديم مختبر، تقديم مشرف، صانع محتوى وشراكة
- حماية: حذف دعوات السيرفرات الخارجية، كتم مؤقت ضد السبام، سجل إشراف
- `/announce` إعلان رسمي مع منشن رتبة الإشعارات
- `/post-rules`، `/ticket-panel`، `/clear`، `/ping`، `/server`، `/userinfo`

## التركيب (من الجوال)
1. ادخل https://discord.com/developers/applications وسجّل دخولك.
2. **New Application** وسمّها `SUBAH STUDIO`.
3. من القائمة: **Bot** ← **Add Bot** ← **Reset Token** وانسخ التوكن.
   ⚠️ التوكن سرّي: لا ترسله لأحد ولا تحطه في أي شات. ينحط في الاستضافة بس.
4. في نفس صفحة Bot فعّل: **Server Members Intent** و **Message Content Intent**.
5. ارفع ملفات البوت على استضافتك، وحط متغير بيئة اسمه `DISCORD_TOKEN` وقيمته التوكن، وشغّل `python main.py` (يثبّت `requirements.txt` أولاً).
6. ادعُ البوت لسيرفرك من **OAuth2 ← URL Generator**: اختر `bot` و `applications.commands`،
   والصلاحيات: Manage Channels, Manage Roles, Manage Messages, Kick/Ban, Moderate Members,
   Send Messages, Embed Links, Read Message History.
   أو استخدم الرابط الجاهز واستبدل `CLIENT_ID` برقم تطبيقك (من صفحة General Information):
   `https://discord.com/oauth2/authorize?client_id=CLIENT_ID&scope=bot+applications.commands&permissions=1100320599286`
7. بعد دخول البوت: اسحب رتبته فوق الرتب اللي بيديرها (تحت رتبتك).
8. في أي قناة اكتب `/setup-server` وخلاص — السيرفر يجهز بنفسه.

## ملاحظات
- قنوات المنتدى (الاقتراحات وبلاغات الأخطاء) تحتاج تفعيل Community في السيرفر؛
  إذا ما كانت مفعّلة، البوت ينشئها قنوات نصية عادية.
- ربط Roblox ورتبة «تاجر موثّق» يكون ببوت Bloxlink بجانب بوتنا.
