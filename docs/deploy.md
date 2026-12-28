# Put InsightAgent online

This guide uses Google Cloud Run. It builds the `Dockerfile`, gives the app an HTTPS
address, and stops it while nobody uses it.

**Read this first**

- **You need a Google Cloud account with a payment method.** New customers get a free
  trial: $300 of credit for 90 days. Google does not bill you during the trial, unless
  you upgrade to a paid account yourself. When the trial ends without an upgrade, the app
  stops. See [the free trial](https://docs.cloud.google.com/free/docs/free-cloud-features).
- **After the trial, small costs are possible.** Cloud Run has a free monthly amount, but
  the image is about 0.6 GB and only 0.5 GB of storage is free. Read the
  [pricing page](https://cloud.google.com/run/pricing).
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
docker run --rm -p 127.0.0.1:8080:8080 --env-file backend/.env -e ACCESS_CODE=choose-a-long-one -e DEMO_MODE=true -e MAX_QUESTIONS_PER_DAY=30 insightagent
```

Open http://localhost:8080 and create an account with the access code. Press Ctrl+C to stop.

## 2. Create the project and the secrets

1. Create a project in the [Google Cloud console](https://console.cloud.google.com) and
   turn on billing for it.
2. Open *Secret Manager*, turn it on, and create two secrets:
   - `groq-api-key`: your API key
   - `access-code`: a code with at least 12 characters. Visitors need it to create an
     account.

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
for secret in groq-api-key access-code; do
  gcloud secrets add-iam-policy-binding $secret \
    --member="serviceAccount:insightagent@$(gcloud config get project).iam.gserviceaccount.com" \
    --role=roles/secretmanager.secretAccessor
done
```

Allow Google's build service to build the app, then wait about two minutes:

```bash
gcloud projects add-iam-policy-binding $(gcloud config get project) \
  --member="serviceAccount:$(gcloud projects describe $(gcloud config get project) --format='value(projectNumber)')-compute@developer.gserviceaccount.com" \
  --role=roles/run.builder
```

Download the code and deploy it. The build takes several minutes.

```bash
git clone https://github.com/vdn1805-svg/insightagent.git
cd insightagent
gcloud run deploy insightagent --source . --region us-central1 \
  --service-account="insightagent@$(gcloud config get project).iam.gserviceaccount.com" \
  --memory 2Gi --cpu 1 --min-instances 0 --max-instances 1 --timeout 300 \
  --set-secrets GROQ_API_KEY=groq-api-key:latest,ACCESS_CODE=access-code:latest \
  --set-env-vars LLM_PROVIDER=groq,DEMO_MODE=true,MAX_QUESTIONS_PER_DAY=30 \
  --allow-unauthenticated
```

`--allow-unauthenticated` means that Google asks for no login, because the app has its own.
Keep `--max-instances 1`: the accounts and the question count exist only inside one
instance, and it also limits the costs.

## 4. Check it

Open the address that the command prints, in a private browser window:

1. Creating an account works with the access code, and is refused without it.
2. "Which 5 customers spent the most?" gives Helena Holý, 49.62.
3. Upload `store_sales.csv`. It must not appear for a second account in another browser.

## What to know

- The first visit after a break is slow, because the app has to start.
- **Accounts, uploads and history are lost when the app stops or restarts**, which also
  happens after a quiet time. That is fine for a demo. To keep them, the app would need
  a database service, which is not part of this project yet.
- The question count starts again at the same time. So the daily limit is a help against heavy use, not a guarantee. The limit of your LLM plan is
  the real one.
- Emails are not checked and passwords cannot be reset. That is enough for a demo, but not
  for private data.

## Take it offline

```bash
gcloud run services delete insightagent --region us-central1
```

To be sure that nothing costs money, delete the whole project under *IAM & Admin >
Settings*. Also delete the API key at your LLM provider.
