# Hugging Face GPU (ZeroGPU)

1. huggingface.co তে account খুলুন, email verify করুন। Free account-এ নিজের ZeroGPU Space বানাতে account-এর বয়স ৩০ দিনের বেশি হতে হয়।
2. Settings → Access Tokens → New token → type **Write** → copy করুন।
3. GitHub repo → Settings → Secrets and variables → Actions → New repository secret: নাম `HF_TOKEN`। একাধিক token হলে প্রতি লাইনে ১টা করে লিখুন:

```
hf_প্রথম_token
hf_দ্বিতীয়_token
```

একটার quota শেষ হলে বা কাজ না করলে পরেরটা ব্যবহার হবে। একই account-এর একাধিক token দিলে quota বাড়ে না।
4. Actions → Video Production → Run workflow → mode: `hf`।

Free GPU দিনে ৫ মিনিট। শেষ হয়ে গেলে যতটা clip হয়েছে তা দিয়েই final.mp4 হবে।
