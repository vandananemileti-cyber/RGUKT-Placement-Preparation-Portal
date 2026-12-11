# RGUKT AI Placement Assistant

This version adds a floating chatbot button directly to `index.html` and connects it to a Flask backend using the OpenAI Responses API.

## 1. Install Python packages

From the project folder:

```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 2. Create the API key file

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Edit `.env` and replace the placeholder with your OpenAI API key:

```env
OPENAI_API_KEY=your_real_api_key_here
OPENAI_MODEL=gpt-5
```

Keep `.env private. Do not upload it to GitHub or put the key in HTML/JavaScript.

## 3. Run the whole website

From `backend`:

```bash
source venv/bin/activate
python3 app.py
```

Open:

`http://127.0.0.1:5000`

The homepage and chatbot are served by the same Flask server. Click the **AI Assistant** button in the bottom-right corner.

## 4. If the chatbot says the API key is not configured

Make sure:

- `backend/.env` exists
- `OPENAI_API_KEY` is set correctly
- you restarted `python3 app.py` after editing `.env`
- your OpenAI API account/project can make API requests

## 5. Test without the AI

If you want to test only the webpage first, open `index.html` with Live Server. The homepage works, but the real `/api/chat` endpoint requires the Flask server above.
