# Demo script (about 5 minutes)

Start the app and open it in a browser:

```bash
pip install -r requirements.txt
streamlit run app.py
```

The example student is created automatically the first time. To start over:
**Reset the demo student** on the welcome screen, or `python -m studybuddy demo`.

## The story

**Maja Example** (fictional) started the MSc in Economics and Finance, Applied track,
in September. It is the end of the 1st semester and exams are coming. They told the
app that podcasts and evenings suit them best. Their study history says otherwise.

## Walkthrough

1. **Welcome screen.** Three ways in: try the demo, log in, or sign up. Sign-up asks only
   for programme, start term and track, then adds that semester's courses.
   *A CBS version would use the CBS login and real enrolment data instead.*
   Click **Log in as Maja**.
2. **Home.** The four courses of the semester with progress and reviews due; the three
   concepts Maja most needs help with (hypothesis testing, derivatives, time series) with
   the reason and a first step; *What your behaviour shows*: diagrams work far better than
   the podcasts they expected, and their best results come in the **afternoon**, not the
   evening they named.
3. **My road map.** Search *hypothesis testing*: where it is taught, applied and expected
   across the programme, and a personal plan: fix probability distributions first, steps in
   Maja's best formats, the literature from the courses that teach it, and when to study
   (afternoon, 25-minute sessions). Scroll to the board: every course of the Applied track by
   semester, with readiness and weak concepts. Switch the track to see the Advanced courses.
4. **Course plan** (pick *Applied Econometrics* in the sidebar): next topic, reviews due,
   topics ready and blocked by missing prerequisites; and *what you said vs what your
   behaviour shows* as a chart.
5. **Study buddy.** A saved conversation: the buddy explains p-values with a picture,
   because that works for Maja, checks understanding, catches the classic misreading, and
   offers a podcast-style recap for the bus. With Claude credentials
   (`ANTHROPIC_API_KEY`) you can continue the chat live, e.g. *"Which concepts do I need
   help with?"* or *"Make me a podcast episode on time series"*.
6. **My study skill.** Maja's own SKILL.md: everything the buddy knows about how to teach
   them in one readable file: language and answer style, formats (said vs shown), best time,
   courses and weak concepts, the buddy's notes, and *My own rules* that Maja wrote ("Picture
   first, formula second", "If I say 'bus mode', give me a podcast-style version"). Change the
   tone or add a rule and save: the file updates at once and the buddy follows it from the next
   message. Download it as a zip for Claude.ai, so the student can take "how to teach me" with them.
7. **Know yourself.** The questionnaire and the 4-question morning/evening check.

## Points to make

- The road map comes from the official CBS course catalogue, so it covers every course.
  Nobody has to write course material first.
- Concepts are shared across courses: what you prove once counts everywhere it is used.
- The questionnaire is only a first guess. Behaviour (questions asked, ratings, check results
  by format and time of day) takes over.
- Student data stays with the student (`data/students/`), and the study skill is theirs to
  read, edit and take with them.

## Sharing it online

For a link others can open: push the repository to GitHub and deploy `app.py` on
Streamlit Community Cloud (free, from your GitHub account). The demo student is created
on first start. Add `ANTHROPIC_API_KEY` under the app's *Secrets* only if live chat should
work, and keep in mind that visitors then use your Claude credit. Files written on that
host are temporary, which is fine for a demo but not for real students.
