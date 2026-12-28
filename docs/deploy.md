# Put InsightAgent online

This guide uses Google Cloud Run. It builds the `Dockerfile`, gives the app an HTTPS
address, and stops it while nobody uses it.

**Read this first**

- **You need a Google Cloud account with a payment method.** Cloud Run has a free
  monthly amount, and a small demo should stay inside it. Google charges for anything
  above it, and may charge small amounts for storing the image. Prices can change, so
  read the [pricing page](https://cloud.google.com/run/pricing).
- **Set a budget alert** under *Billing > Budgets & alerts*. It sends an email, but
  does not stop the costs.
- **Every question uses your LLM plan.** Use an API key made only for this, so that you
  can delete it later without breaking anything else.
- **The app needs 1 GB of memory or more.** With 512 MB it was stopped in our test. The
  guide uses 2 GB.

## 1. Try the same setup on your computer

Start Docker Desktop. Then, from the project folder:

```powershell
docker build -t insightagent .
docker run --rm -p 127.0.0.1:8080:8080 --env-file backend/.env -e APP_PASSWORD=choose-a-long-one -e DEMO_MODE=true -e MAX_QUESTIONS_PER_DAY=30 insightagent
```

Open http://localhost:8080 and enter the password. Press Ctrl+C to stop.

## 2. Create the project and the secrets

1. Create a project in the [Google Cloud console](https://console.cloud.google.com) and
   turn on billing for it.
2. Open *Secret Manager*, turn it on, and create two secrets:
   - `groq-api-key`: your API key
   - `app-password`: a password with at least 12 characters, for your visitors

Type them on that page yourself. Never put them in a command, in the code or in a chat.

## 3. Deploy

Open [Cloud Shell](https://shell.cloud.google.com), a terminal in the browser that has
all the tools. Replace `YOUR_PROJECT_ID`, then run these commands one at a time.

```bash
gcloud config set project YOUR_PROJECT_ID
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
```

Create an identity for the app that can read these two secrets and nothing else:

```bash
gcloud iam service-accounts create insightagent
for secret in groq-api-key app-password; do
  gcloud secrets add-iam-policy-binding $secret \
    --member="serviceAccount:insightagent@$(gcloud config get project).iam.gserviceaccount.com" \
    --role=roles/secretmanager.secretAccessor
done
```

Download the code and deploy it. The build takes several minutes.

```bash
git clone https://github.com/vdn1805-svg/insightagent.git
cd insightagent
gcloud run deploy insightagent --source . --region us-central1 \
  --service-account="insightagent@$(gcloud config get project).iam.gserviceaccount.com" \
  --memory 2Gi --cpu 1 --min-instances 0 --max-instances 1 --timeout 300 \
  --set-secrets GROQ_API_KEY=groq-api-key:latest,APP_PASSWORD=app-password:latest \
  --set-env-vars LLM_PROVIDER=groq,DEMO_MODE=true,MAX_QUESTIONS_PER_DAY=30 \
  --allow-unauthenticated
```

`--allow-unauthenticated` means that Google asks for no login. The app asks for its own
password. Keep `--max-instances 1`: the visitors and the question count are kept in the
memory of one instance, and it also limits the costs.

## 4. Check it

Open the address that the command prints, in a private browser window:

1. The app asks for the password, and refuses a wrong one.
2. "Which 5 customers spent the most?" gives Helena Holý, 49.62.
3. Upload `store_sales.csv`. It must not appear in a second private window of another
   browser.

## What to know

- The first visit after a break is slow, because the app has to start.
- Uploads and the question count are lost when the app stops or restarts. So the daily
  limit is a help against heavy use, not a guarantee. The limit of your LLM plan is
  the real one.
- Everyone uses the same password. That is enough for a demo, but not for private data.

## Take it offline

```bash
gcloud run services delete insightagent --region us-central1
```

To be sure that nothing costs money, delete the whole project under *IAM & Admin >
Settings*. Also delete the API key at your LLM provider.
