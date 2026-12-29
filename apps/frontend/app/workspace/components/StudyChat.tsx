"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, MessageCircle } from "lucide-react";

import { askGeneral, askPaper, type ChatMessage } from "../chatApi";

const MAX_QUESTION = 2000;
const PAPER_EXAMPLES = ["Summarize the paper", "What did the authors find?", "What are the limitations?"];
const GENERAL_EXAMPLES = ["What is a control group?", "What does a p-value mean?"];

// "What is a Bayesian network?" can be explained without the paper; "What did they measure?" cannot.
const CONCEPT = /^(?:what(?:'s| is| are| does| do)|explain|define|how (?:does|do))\b/i;
const ABOUT_PAPER = /\b(?:papers?|authors?|study|they|their|this|it|here|figure|fig|table|section|results?)\b/i;

/** Enter sends. With a paper open, answers come from that paper; otherwise from general knowledge. */
export default function StudyChat({ paperId }: { paperId: string | null }) {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [waiting, setWaiting] = useState<string | null>(null);
  const [error, setError] = useState("");

  const request = useRef<AbortController | null>(null);
  const nextId = useRef(0);
  const log = useRef<HTMLDivElement>(null);

  useEffect(() => () => request.current?.abort(), []);

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [messages, waiting]);

  async function send(text: string, general = paperId === null) {
    const asked = text.trim();
    if (!asked || request.current) return;

    const controller = new AbortController();
    request.current = controller;
    setWaiting(asked);
    setQuestion("");
    setError("");

    try {
      let answer = general || paperId === null
        ? await askGeneral(asked, controller.signal)
        : await askPaper(paperId, asked, messages, controller.signal);
      if (!answer.answered && CONCEPT.test(asked) && !ABOUT_PAPER.test(asked)) {
        answer = await askGeneral(asked, controller.signal);
      }
      if (controller.signal.aborted) return;
      const id = nextId.current++;
      setMessages((previous) => [...previous, { id, question: asked, answer }]);
    } catch (cause) {
      if (controller.signal.aborted) return;
      setError(cause instanceof Error ? cause.message : "Unable to get an answer.");
      // Enter tries again, unless something new was typed meanwhile.
      setQuestion((typed) => typed || asked);
    } finally {
      if (request.current === controller) {
        request.current = null;
        setWaiting(null);
      }
    }
  }

  function cancel() {
    const asked = waiting;
    request.current?.abort();
    request.current = null;
    setWaiting(null);
    setQuestion((typed) => typed || (asked ?? ""));
  }

  const bubble = "ml-auto w-fit max-w-[90%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-[#665185] px-3 py-2 text-sm text-white";

  return (
    <section className="fa-study-card min-w-0" aria-labelledby="study-chat-heading">
      <div className="flex items-center gap-2">
        <MessageCircle size={19} className="text-[#665185]" aria-hidden="true" />
        <h3 id="study-chat-heading" className="fa-heading flex-1 text-lg">
          {paperId ? "Ask about this paper" : "Ask a study question"}
        </h3>
        {messages.length > 0 && !waiting && (
          <button type="button" className="text-xs text-[#665185] underline" onClick={() => { setMessages([]); setError(""); }}>
            Clear chat
          </button>
        )}
      </div>

      <p className="fa-muted mt-2 text-xs leading-5">
        {paperId
          ? "Answers come from the open paper and show the pages they use."
          : "These answers are general knowledge and may contain mistakes. Open a PDF to ask about a paper."}
      </p>

      {messages.length === 0 && !waiting && (
        <div className="mt-3 flex flex-wrap gap-2">
          {(paperId ? PAPER_EXAMPLES : GENERAL_EXAMPLES).map((example) => (
            <button key={example} type="button" onClick={() => void send(example)}
              className="rounded-full border border-[#d8cde8] bg-white px-3 py-1.5 text-xs hover:border-[#665185]">
              {example}
            </button>
          ))}
        </div>
      )}

      {(messages.length > 0 || waiting) && (
        <div ref={log} role="log" aria-label="Conversation" tabIndex={0}
          style={{ scrollbarWidth: "thin", scrollbarColor: "#c9bbdf transparent" }}
          className="mt-3 max-h-[420px] space-y-3 overflow-y-auto pr-1">
          {messages.map(({ id, question: asked, answer }) => (
            <div key={id} className="space-y-2">
              <p className={bubble}>{asked}</p>
              <div className="w-fit max-w-[95%] space-y-2 rounded-2xl rounded-bl-md border border-[#d8cde8] bg-white px-3 py-2 text-sm leading-6">
                {answer.kind === "general" && (
                  <p className="fa-muted text-xs">{paperId ? "General knowledge, not from this paper" : "General knowledge"}</p>
                )}
                <p className="whitespace-pre-wrap break-words">{answer.text}</p>
                {answer.sources.length > 0 && (
                  <details className="text-xs" open={!answer.answered}>
                    <summary className="cursor-pointer font-medium text-[#665185]">
                      From page {[...new Set(answer.sources.map((source) => source.page_number))].join(", ")}
                    </summary>
                    {answer.sources.map((source, index) => (
                      <p key={index} className="fa-muted mt-1 break-words">Page {source.page_number}: {source.quote}</p>
                    ))}
                  </details>
                )}
                {!answer.answered && (
                  <button type="button" disabled={waiting !== null} onClick={() => void send(asked, true)}
                    className="text-xs text-[#665185] underline disabled:opacity-50">
                    Answer from general knowledge instead
                  </button>
                )}
              </div>
            </div>
          ))}
          {waiting && (
            <div className="space-y-2">
              <p className={bubble}>{waiting}</p>
              <p role="status" className="fa-muted flex items-center gap-3 text-sm">
                <span className="animate-pulse">{paperId ? "Reading the paper…" : "Thinking…"}</span>
                <button type="button" className="text-xs text-[#665185] underline" onClick={cancel}>Cancel</button>
              </p>
            </div>
          )}
        </div>
      )}

      {error && <p role="alert" className="mt-3 text-sm text-red-800">{error}</p>}

      <div className="relative mt-3">
      <textarea
        aria-label="Your question"
        aria-describedby="study-chat-hint"
        value={question}
        maxLength={MAX_QUESTION}
        rows={2}
        enterKeyHint="send"
        placeholder={paperId ? "Ask anything about this paper…" : "Explain a concept…"}
        className="block w-full min-w-0 resize-none rounded-2xl border border-[#d8cde8] bg-white py-3 pl-3 pr-14 text-sm text-gray-900"
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={(event) => {
          // Enter also confirms a word in some keyboards (for example Chinese); that must not send.
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          void send(question);
        }}
      />
      <button type="button" aria-label="Send" title="Send" disabled={waiting !== null || !question.trim()}
        onClick={() => void send(question)}
        className="absolute bottom-2.5 right-2.5 flex h-9 w-9 items-center justify-center rounded-full bg-[#665185] text-white hover:bg-[#54416f] disabled:bg-[#d8cde8]">
        <ArrowUp size={18} strokeWidth={2.4} aria-hidden="true" />
      </button>
      </div>
      <p id="study-chat-hint" className="fa-muted mt-1 text-xs">
        Press Enter to send, Shift + Enter for a new line.
        {question.length > MAX_QUESTION - 200 && ` ${question.length}/${MAX_QUESTION}`}
      </p>
    </section>
  );
}
