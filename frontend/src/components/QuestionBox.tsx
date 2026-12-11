import { useState } from "react";
import type { SourceCapabilities } from "../api/types";

interface Props {
  caps: SourceCapabilities;
  busy: boolean;
  onSubmit: (question: string) => void;
}

export function QuestionBox({ caps, busy, onSubmit }: Props) {
  const [question, setQuestion] = useState(caps.example_questions[0] ?? "");
  const submit = () => question.trim() && !busy && onSubmit(question.trim());
  return (
    <form
      className="question-box"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <label htmlFor="question" className="section-title">
        Question for the agents
      </label>
      <textarea
        id="question"
        value={question}
        maxLength={500}
        rows={4}
        onChange={(e) => setQuestion(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
        }}
      />
      <div className="chips">
        {caps.example_questions.map((q) => (
          <button type="button" key={q} className="chip" onClick={() => setQuestion(q)}>
            {q}
          </button>
        ))}
      </div>
      <button className="primary" type="submit" disabled={busy || !question.trim()}>
        {busy ? "Running..." : "Run analysis"}
      </button>
      <p className="hint">Agent runs make about ten model calls and usually take one to two minutes. The public demo limits agent runs per hour.</p>
    </form>
  );
}
