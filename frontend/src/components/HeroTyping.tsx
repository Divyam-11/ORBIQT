"use client";

import { Fragment, useEffect, useState } from "react";

import "./HeroTyping.css";

const LINES = ["Predict with Precision.", "Connect with Confidence."] as const;
const FULL_TEXT = LINES.join(" ");
const TOTAL_CHARACTERS = LINES.reduce((total, line) => total + line.length, 0);

type HeroTypingProps = {
  /** Optional 0–1 reveal amount for scroll-driven versions of the hero. */
  revealProgress?: number;
  /** Stop the timer and hold the complete heading. */
  freeze?: boolean;
};

export default function HeroTyping({ revealProgress, freeze = false }: HeroTypingProps = {}) {
  const [animatedCharacters, setAnimatedCharacters] = useState(0);

  useEffect(() => {
    if (revealProgress !== undefined || freeze) return undefined;

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return undefined;
    }

    let characterIndex = 0;
    let timeout: number;

    function type() {
      if (characterIndex >= TOTAL_CHARACTERS) {
        timeout = window.setTimeout(backspace, 1300);
        return;
      }

      characterIndex += 1;
      setAnimatedCharacters(characterIndex);
      timeout = window.setTimeout(type, 34);
    }

    function backspace() {
      if (characterIndex <= 0) {
        timeout = window.setTimeout(type, 180);
        return;
      }

      characterIndex -= 1;
      setAnimatedCharacters(characterIndex);
      timeout = window.setTimeout(backspace, 24);
    }

    timeout = window.setTimeout(type, 180);

    return () => {
      window.clearTimeout(timeout);
    };
  }, [freeze, revealProgress]);

  const visibleCharacters = freeze
    ? TOTAL_CHARACTERS
    : revealProgress === undefined
    ? animatedCharacters
    : Math.min(TOTAL_CHARACTERS, Math.max(0, Math.round(revealProgress * TOTAL_CHARACTERS)));

  let characterIndex = 0;

  return (
    <h1 id="hero-title" className="display" aria-label={FULL_TEXT}>
      {LINES.map((line, lineIndex) => (
        <Fragment key={line}>
          {Array.from(line).map((character) => {
            const index = characterIndex;
            characterIndex += 1;
            const isVisible = index < visibleCharacters;
            const className = [
              "typing-char",
              isVisible ? "is-visible" : "",
              character === "." ? "dot" : "",
            ].filter(Boolean).join(" ");

            return <span className={className} aria-hidden="true" key={`${lineIndex}-${index}`}>{character}</span>;
          })}
          {lineIndex < LINES.length - 1 && <br />}
        </Fragment>
      ))}
    </h1>
  );
}
