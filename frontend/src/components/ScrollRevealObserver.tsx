"use client";

import { useEffect } from "react";

const SELECTOR = "[data-scroll-reveal]";

export default function ScrollRevealObserver() {
  useEffect(() => {
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const observed = new WeakSet<Element>();
    const observer = reducedMotion.matches
      ? null
      : new IntersectionObserver(
          (entries) => {
            entries.forEach((entry) => {
              entry.target.classList.toggle("is-visible", entry.isIntersecting);
            });
          },
          {
            threshold: 0.14,
            rootMargin: "-10% 0px -12% 0px",
          },
        );

    const register = (element: HTMLElement) => {
      if (observed.has(element)) return;
      observed.add(element);

      if (reducedMotion.matches) {
        element.classList.add("is-visible");
        return;
      }

      const delay = element.dataset.scrollDelay;
      if (delay) element.style.setProperty("--scroll-delay", `${delay}ms`);
      observer?.observe(element);
    };

    const registerTree = (node: Node) => {
      if (!(node instanceof HTMLElement)) return;
      if (node.matches(SELECTOR)) register(node);
      node.querySelectorAll<HTMLElement>(SELECTOR).forEach(register);
    };

    document.querySelectorAll<HTMLElement>(SELECTOR).forEach(register);

    // Result sections are rendered after an analysis request. Keep the reveal
    // system aware of those new nodes so they do not remain permanently hidden.
    const mutations = new MutationObserver((records) => {
      records.forEach((record) => record.addedNodes.forEach(registerTree));
    });
    mutations.observe(document.body, { childList: true, subtree: true });

    return () => {
      observer?.disconnect();
      mutations.disconnect();
    };
  }, []);

  return null;
}
