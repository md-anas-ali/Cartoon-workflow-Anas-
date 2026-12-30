# Lightning AI ও SageMaker Studio Lab

## Lightning AI (workflow থেকে চলে)
1. lightning.ai-তে একটা আলাদা Studio বানান (কাজ শেষে এটি বন্ধ করে দেওয়া হয়)।
2. Secrets: `LIGHTNING_USER_ID`, `LIGHTNING_API_KEY` (Account settings → Keys)।
3. Variables: `LIGHTNING_TEAMSPACE` (owner/teamspace), `LIGHTNING_STUDIO`, ঐচ্ছিক `LIGHTNING_MACHINE` (default T4)।
4. Actions → Video Production → mode: `lightning`

## SageMaker Studio Lab (হাতে চালাতে হয়, শুধু পুরনো account)
নতুন account খোলা বন্ধ, আর workflow থেকে চালানোর API এখানে ব্যবহার করা হয়নি।
1. mode `story` চালিয়ে artifact থেকে `story.json` নিন।
2. Studio Lab-এ GPU runtime চালু করুন, repo clone করে `story.json` repo folder-এ রাখুন।
3. `python studiolab_run.py`
4. `final.mp4` download করুন। Model `/tmp`-এ থাকে, তাই নতুন session-এ আবার নামবে।

## Modal (workflow থেকে চলে)
1. modal.com-এ account খুলুন। Starter plan-এ মাসে $30 credit পাওয়া যায়; GPU-র জন্য payment method লাগতে পারে।
2. Settings → API Tokens থেকে token নিয়ে GitHub Secrets-এ `MODAL_TOKEN_ID` ও `MODAL_TOKEN_SECRET` দিন।
3. Actions → Video Production → mode: `modal` (প্রথমবার CLIPS=1)।
4. Credit শেষ হলে টাকা কাটতে পারে, তাই Modal-এ spend limit দিন।
