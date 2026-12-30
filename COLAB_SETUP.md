# Colab login (একবার করলেই হবে)

Repo → Settings → Secrets and variables → Actions → New repository secret:

- `COLAB_CLIENT_ID`
- `COLAB_CLIENT_SECRET`
- `COLAB_REFRESH_TOKEN`

সব secret-এ একাধিক মান প্রতি লাইনে একটা করে দেওয়া যায়। এক secret-এর N নম্বর লাইন অন্যগুলোর N নম্বর লাইনের সাথে জোড়া হয়; কোনো secret-এ ১টা লাইন থাকলে সেটা সবার জন্য ব্যবহার হয়।

MacroFlow-তে যে মান দিয়েছেন সেগুলোই দিন। GitHub পুরোনো secret দেখায় না, তাই মান হাতে না থাকলে নতুন করে বানান:

1. Google Cloud Console-এ একটা project-এ **Colaboratory API** enable করুন।
2. Credentials → OAuth client ID → **Web application**। Redirect URI: `https://developers.google.com/oauthplayground`
3. https://developers.google.com/oauthplayground → gear → **Use your own OAuth credentials** → ID ও secret দিন।
4. Scope: `https://www.googleapis.com/auth/colaboratory` → Authorize → **Exchange authorization code for tokens** → refresh token copy করুন।

OAuth consent screen **Testing** অবস্থায় থাকলে refresh token ৭ দিন পরে বাতিল হয়। Publish করে নিন।

## চালানো
Actions → Video Production → Run workflow → mode: `colab`। `videos` ঘরে কয়টা ভিডিও চান দিন (default ১০)। প্রতিটার গল্প আলাদা। শেষে artifact-এ `video1.mp4` … `video10.mp4` পাবেন (১টা দিলে `final.mp4`)।

- GPU একটার পর একটা ভিডিও বানায়, model একবারই load হয়।
- Colab বন্ধ হয়ে গেলে নতুন GPU নিয়ে (মোট ৩ বার পর্যন্ত চেষ্টা) বাকি ক্লিপগুলো বানায়।
- অর্ধেক হওয়া ভিডিও `videoN_partial.mp4` নামে থাকে।
- GitHub Actions-এর সময়সীমা ৬ ঘণ্টা, আর free Colab আগেও বন্ধ হতে পারে। তাই ১০টা পুরো হবেই, সেই নিশ্চয়তা নেই।

ঐচ্ছিক variables: `COLAB_ACCELERATOR` (default T4), `SEED`, `STEPS`, `VIDEO_STYLE`, `CLIPS`, `VOICE`, `LANGUAGE`।

## ভিডিও model
Default: LTX-Video 2B 0.9.6 distilled (T2V), ৮ step (colab, lightning, modal mode)। আগের Wan 2.1-এ ফিরতে repository variable `VIDEO_MODEL=wan` দিন।

LTX রাখা হয় `model-cache-v2` Release-এ (Wan: `model-cache-v1`)। একবার **Save Model** workflow চালান।
