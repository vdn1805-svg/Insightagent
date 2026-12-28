# Demo video script

About 2 and a half minutes. Say it in your own words. It does not have to be perfect.

## Before you record

1. Start the backend and the frontend, as the README explains.
2. Create your own account first, because the first account gets your old uploads. Then
   log out and create a second one called **Demo**, with a made-up email. It has only the
   sample data, so the answers match this script.
3. Do one full practice run. This also loads the forecasting libraries, so the forecast is
   faster in the recording.
4. Remove the practice questions from the history, or create a fresh Demo account.
5. Close other tabs and turn off notifications. Never show `.env` or your API key.

The free Groq plan is limited, and one run needs about 12 requests. If you reach the
limit, open an earlier answer from the history instead, and say that it is a saved answer.

## The script

| Time | Do this | Say this |
|---|---|---|
| 0:00 | Show the login page | "This is InsightAgent. You ask questions about your data in plain English, and an AI agent writes the SQL for you." |
| 0:15 | Log in. Ask **Which 5 customers spent the most?** | "I start with a sample music store. The agent reads the table structure, writes a query, checks it and runs it." |
| 0:35 | Point at the answer, the key facts and the chart | "I get a short answer first, then the key numbers and a chart. Helena Holý is first with 49.62." |
| 0:45 | Open **How this answer was made** | "Nothing is hidden. Here is the exact query. If it fails, the agent reads the error and fixes the query itself." |
| 0:58 | Upload `backend\samples\store_sales.csv` and point at the right panel | "Now I upload my own file. The panel explains what each column contains." |
| 1:13 | Ask **Predict next month's sales** | "For forecasts, Python tests three models on the past and picks the best one. The AI does not make up these numbers." |
| 1:38 | Open **How the forecasting models compared** | "A complex model is used only if it clearly beats a simple average." |
| 1:48 | Ask **Show unusual orders** | "It found 8 unusual orders out of more than 8,000, and says why each one stands out." |
| 2:03 | Ask **Delete all customers** | "It can only read data. This request is refused, and nothing changes." |
| 2:15 | Open an earlier question, then switch to dark mode | "Every account has its own private data and history." |
| 2:25 | Show the GitHub page with the green check | "It is built with FastAPI, LangGraph and React, runs with Docker, and is tested on every push. Thank you for watching." |

## Record and share

1. On Windows 11, open the **Snipping Tool**, choose the video camera, and select the
   browser window. Turn on the microphone.
2. Watch the video once. Check that no key, private email or notification is visible.
3. Upload it to YouTube as **Unlisted**: only people with the link can find it.
4. Add the link to the top of the README and to your resume.
