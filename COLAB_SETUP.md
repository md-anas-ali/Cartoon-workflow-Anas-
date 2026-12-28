# Colab login (একবার করলেই হবে)

Repo → Settings → Secrets and variables → Actions → New repository secret:

- `COLAB_CLIENT_ID`
- `COLAB_CLIENT_SECRET`
- `COLAB_REFRESH_TOKEN`

MacroFlow-তে যে মান দিয়েছেন সেগুলোই দিন। GitHub পুরোনো secret দেখায় না, তাই মান হাতে না থাকলে নতুন করে বানান:

1. Google Cloud Console-এ একটা project-এ **Colaboratory API** enable করুন।
2. Credentials → OAuth client ID → **Web application**। Redirect URI: `https://developers.google.com/oauthplayground`
3. https://developers.google.com/oauthplayground → gear → **Use your own OAuth credentials** → ID ও secret দিন।
4. Scope: `https://www.googleapis.com/auth/colaboratory` → Authorize → **Exchange authorization code for tokens** → refresh token copy করুন।

OAuth consent screen **Testing** অবস্থায় থাকলে refresh token ৭ দিন পরে বাতিল হয়। Publish করে নিন।

## চালানো
Actions → Video Production → Run workflow → mode: `colab`। শেষে artifact-এ `final.mp4` পাবেন।

ঐচ্ছিক variables: `COLAB_ACCELERATOR` (default T4), `SEED`, `STEPS`, `VIDEO_STYLE`, `CLIPS`, `VOICE`, `LANGUAGE`।
