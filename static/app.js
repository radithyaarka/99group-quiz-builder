const form = document.getElementById("quiz-form");
const topicInput = document.getElementById("topic");
const numInput = document.getElementById("num");
const difficultyInput = document.getElementById("difficulty");
const generatorInput = document.getElementById("generator");
const statusEl = document.getElementById("status");
const quizEl = document.getElementById("quiz");
const resultEl = document.getElementById("result");
const generateBtn = document.getElementById("generate");

let currentQuiz = null;
let answers = new Map();

const VISIBLE_CHIPS = 10;

document.querySelectorAll(".chip").forEach((chip, index) => {
  if (index >= VISIBLE_CHIPS) chip.classList.add("is-hidden");
  chip.addEventListener("click", () => {
    topicInput.value = chip.dataset.topic;
    topicInput.focus();
  });
});

const chipBar = document.getElementById("topic-chips");
if (chipBar) {
  const all = chipBar.querySelectorAll(".chip");
  if (all.length > VISIBLE_CHIPS) {
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "chip more";
    toggle.textContent = `Show all ${all.length} topics`;
    toggle.addEventListener("click", () => {
      const opening = toggle.dataset.open !== "true";
      toggle.dataset.open = String(opening);
      all.forEach((chip, index) => {
        if (index < VISIBLE_CHIPS) return;
        chip.classList.toggle("is-hidden", !opening);
      });
      toggle.textContent = opening ? "Show fewer topics" : `Show all ${all.length} topics`;
    });
    chipBar.appendChild(toggle);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const topic = topicInput.value.trim();
  if (topic.length < 2) {
    statusEl.textContent = "Topic must be at least two characters.";
    return;
  }

  generateBtn.disabled = true;
  generateBtn.textContent = "Generating...";
  statusEl.textContent = "Retrieving knowledge and building questions...";
  quizEl.hidden = true;
  resultEl.hidden = true;
  answers = new Map();

  const body = { topic, num_questions: Number(numInput.value) || 8, types: ["mcq", "truefalse"] };
  if (difficultyInput.value) body.difficulty = difficultyInput.value;
  body.generator = generatorInput.value;

  try {
    const response = await fetch("/api/quizzes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`request failed (${response.status})`);
    currentQuiz = await response.json();
    renderQuiz(currentQuiz);
    statusEl.textContent = statusLine(currentQuiz);
  } catch (error) {
    statusEl.textContent = `Could not generate the quiz: ${error.message}. Check the server log, or switch Generator to "Curated bank".`;
  } finally {
    generateBtn.disabled = false;
    generateBtn.textContent = "Generate quiz";
  }
});

function statusLine(quiz) {
  const meta = quiz.meta || {};
  const parts = [];
  if (meta.generator === "llm") {
    parts.push(`${meta.llm_questions} written by the LLM from the knowledge base`);
    if (meta.bank_topup) parts.push(`${meta.bank_topup} topped up from the bank`);
    if ((meta.rejections || []).length) parts.push(`${meta.rejections.length} rejected`);
  } else if (meta.generator === "template") {
    parts.push(`${meta.template_questions} composed from the knowledge base`);
    if (meta.bank_fallback) parts.push(`${meta.bank_fallback} from the curated bank`);
  } else if (meta.fallback_reason) {
    parts.push(`LLM unavailable (${meta.fallback_reason}), using the curated bank`);
  } else {
    parts.push("from the curated bank");
  }
  return parts.join(" · ");
}

function renderQuiz(quiz) {
  quizEl.innerHTML = "";

  quiz.questions.forEach((question, index) => {
    const card = document.createElement("article");
    card.className = "question";
    card.dataset.id = question.id;

    const number = document.createElement("div");
    number.className = "q-index";
    number.textContent = String(index + 1).padStart(2, "0");
    card.appendChild(number);

    const body = document.createElement("div");
    body.className = "q-body";

    const meta = document.createElement("p");
    meta.className = "meta";
    const source = question.source_id ? ` · grounded: ${question.source_id}` : "";
    const template = question.template ? ` · ${question.template}` : "";
    meta.textContent = `${question.generator.toUpperCase()}${template} · ${question.difficulty}${source}`;
    body.appendChild(meta);

    const title = document.createElement("h3");
    title.textContent = question.prompt;
    body.appendChild(title);

    const options = document.createElement("div");
    options.className = "options";
    options.setAttribute("role", "group");
    options.setAttribute("aria-label", `Answer choices for question ${index + 1}`);

    question.options.forEach((option, optionIndex) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "option";
      button.dataset.index = String(optionIndex);

      const key = document.createElement("span");
      key.className = "key";
      key.textContent = String.fromCharCode(65 + optionIndex);
      button.appendChild(key);

      const label = document.createElement("span");
      label.textContent = option;
      button.appendChild(label);

      button.addEventListener("click", () => {
        if (resultEl.hidden === false) return;
        answers.set(question.id, optionIndex);
        options.querySelectorAll(".option").forEach((el) => el.classList.remove("selected"));
        button.classList.add("selected");
        card.classList.add("is-done");
        statusEl.textContent = `${answers.size} of ${quiz.questions.length} answered.`;
      });
      options.appendChild(button);
    });

    body.appendChild(options);
    card.appendChild(body);
    quizEl.appendChild(card);
  });

  const footer = document.createElement("div");
  footer.className = "result";
  const hint = document.createElement("p");
  hint.className = "verdict";
  hint.textContent = "Answer all questions, then grade. Correct answers and explanations appear inline.";
  const grade = document.createElement("button");
  grade.type = "button";
  grade.id = "grade";
  grade.className = "grade";
  grade.textContent = "Grade my quiz";
  footer.appendChild(hint);
  footer.appendChild(grade);
  quizEl.appendChild(footer);

  quizEl.hidden = false;
  quizEl.scrollIntoView({ behavior: "smooth", block: "start" });
}

quizEl.addEventListener("click", (event) => {
  if (!event.target.closest("#grade")) return;
  gradeQuiz();
});

function gradeQuiz() {
  if (!currentQuiz) return;
  let correct = 0;

  currentQuiz.questions.forEach((question) => {
    const card = quizEl.querySelector(`.question[data-id="${question.id}"]`);
    if (!card) return;
    const picked = answers.get(question.id);
    if (picked === question.answer_index) correct += 1;

    card.querySelectorAll(".option").forEach((button) => {
      const index = Number(button.dataset.index);
      button.disabled = true;
      if (index === question.answer_index) button.classList.add("correct");
      else if (index === picked) button.classList.add("wrong");
    });

    if (!card.querySelector(".explanation")) {
      const explanation = document.createElement("p");
      explanation.className = "explanation";
      explanation.textContent = question.explanation;
      const body = card.querySelector(".q-body");
      (body || card).appendChild(explanation);
    }
  });

  const total = currentQuiz.questions.length;
  const pct = Math.round((correct / total) * 100);
  resultEl.hidden = false;
  resultEl.innerHTML = "";

  const score = document.createElement("span");
  score.className = "score";
  score.textContent = `${correct}/${total}`;

  const verdict = document.createElement("p");
  verdict.className = "verdict";
  verdict.textContent = pct === 100
    ? "Every answer is right. Move up a difficulty or try another topic."
    : pct >= 60
      ? "Solid. The explanations under the misses are the part worth keeping."
      : "Worth another pass. Each explanation points at the source item so the correction sticks.";

  resultEl.appendChild(score);
  resultEl.appendChild(verdict);

  statusEl.textContent = `${pct}% correct. Correct answers and explanations are shown under each question.`;
  resultEl.scrollIntoView({ behavior: "smooth", block: "center" });
}
