"use client";

import { ArrowDown, ArrowLeft, ArrowRight, BarChart3, Boxes, BrainCircuit, Layers3, Play, Radar, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState, type CSSProperties } from "react";

import TiltedCard from "@/components/TiltedCard";
import styles from "./BetaSolutions.module.css";

const SOLUTIONS = [
  { title: "CPSS FLEET SCHEDULING", category: "Fleet orchestration", icon: Boxes, href: "/cpss", body: "Run channel-predictive scheduling across the fleet with value, link, and duplicate-content decisions." },
  { title: "LIVE TRACKER", category: "Orbital awareness", icon: Radar, href: "/tracker", body: "Follow orbital position, pass context, and the next contact window from one mission view." },
  { title: "PASS ANALYTICS", category: "Decision intelligence", icon: BarChart3, href: "/analytics", body: "Find the best transmission minute and inspect the physical factors behind the decision." },
  { title: "PASS SIMULATOR", category: "Mission rehearsal", icon: Play, href: "/simulator", body: "Replay a pass minute by minute to see geometry, weather, SNR, and ranking change together." },
  { title: "PAYLOAD SCHEDULING", category: "Payload operations", icon: Layers3, href: "/payloads", body: "Compare telemetry, imagery, and SAR windows before choosing the payload this pass should carry." },
  { title: "AI LOGS", category: "Explainable decisions", icon: BrainCircuit, href: "/ai-logs", body: "Review stored decisions, SHAP receipts, Gemini explanations, latency, and factual inference events." },
  { title: "MODEL VALIDATION", category: "Evidence & confidence", icon: ShieldCheck, href: "/validation", body: "Replay blind-test passes and compare predicted rankings with historical SNR evidence." },
] as const;

const clamp = (value: number) => Math.min(1, Math.max(0, value));
const ease = (value: number) => { const t = clamp(value); return t * t * (3 - 2 * t); };
const number = (index: number) => String(index + 1).padStart(2, "0");
const QUEUED_CARD_ENTRY_OFFSET = 0.3;
const CARD_HOLD_TIMELINE = 0.35;

export default function BetaSolutions() {
  const sectionRef = useRef<HTMLElement>(null);
  const sceneRef = useRef<HTMLDivElement>(null);
  const cardsRef = useRef<Array<HTMLElement | null>>([]);
  const toolkitRef = useRef<HTMLParagraphElement>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const sectionNoteRef = useRef<HTMLParagraphElement>(null);
  const progressRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const activeRef = useRef(0);
  const [active, setActive] = useState(0);

  useEffect(() => {
    const section = sectionRef.current;
    const scene = sceneRef.current;
    if (!section || !scene) return;

    // Short viewports and reduced-motion users get an ordinary, fully readable list.
    const staticLayout = window.matchMedia("(prefers-reduced-motion: reduce), (max-height: 560px)");
    let frame = 0;
    let current = 0;
    let target = 0;
    let previousTime = 0;
    let width = 0;
    let distance = 0;

    const paintHeading = (element: HTMLElement | null, entrance: number, exit: number, enterX: number, exitX: number) => {
      if (!element) return;
      element.style.opacity = String(entrance * (1 - exit));
      element.style.transform = `translate3d(${(1 - entrance) * enterX + exit * exitX}px, ${(1 - entrance) * 16 - exit * 16}px, 0)`;
    };

    const paint = (progress: number) => {
      const timeline = progress * SOLUTIONS.length;
      const selected = Math.min(SOLUTIONS.length - 1, Math.floor(timeline));
      if (selected !== activeRef.current) {
        activeRef.current = selected;
        setActive(selected);
      }

      cardsRef.current.forEach((card, index) => {
        if (!card) return;
        const local = timeline - index;
        // Preload every card after the first so its entry overlaps the previous card's exit.
        const entering = ease((local + (index === 0 ? 0 : QUEUED_CARD_ENTRY_OFFSET)) / 0.28);
        const leaving = ease((local - 0.7) / 0.3);
        const right = 1 - entering;
        const side = right + leaving;
        const depth = local < 0 ? index - selected : local > 1 ? selected - index : 0;
        const stackDepth = Math.max(0, depth);
        const x = (right - leaving) * (distance + stackDepth * (width < 700 ? 11 : 20));
        const y = side * (24 + stackDepth * 9) - Math.sin(clamp(local) * Math.PI) * side * 30;
        const rotate = (right - leaving) * (8 + stackDepth * 1.5);
        const scale = 1 - side * (0.2 + Math.min(stackDepth, 6) * 0.018);
        card.style.transform = `translate(-50%, -50%) translate3d(${x}px, ${y}px, ${-side * (100 + stackDepth * 24)}px) rotateY(${(leaving - right) * 22}deg) rotateZ(${rotate}deg) scale(${scale})`;
        card.style.opacity = String(1 - side * (0.36 + Math.min(stackDepth, 6) * 0.055));
        card.style.filter = `brightness(${1 - side * 0.4})`;
        card.style.zIndex = String(local >= 0 && local <= 1 ? 30 : 16 - stackDepth);
        card.style.setProperty("--card-focus", String(1 - side));
        const position = leaving > 0 ? "left" : entering < 1 ? "right" : "center";
        card.dataset.position = position;
        card.inert = index !== selected || position !== "center";
      });

      if (progressRef.current) progressRef.current.style.transform = `scaleX(${progress})`;
      scene.style.setProperty("--section-progress", String(progress));
      paintHeading(toolkitRef.current, ease(progress / 0.07), ease((progress - 0.94) / 0.06), -48, 48);
      paintHeading(titleRef.current, ease((progress - 0.012) / 0.08), ease((progress - 0.9) / 0.1), -66, 66);
      paintHeading(sectionNoteRef.current, ease((progress - 0.024) / 0.08), ease((progress - 0.86) / 0.14), 72, 72);
      const scrollEnergy = Math.min(Math.abs(target - current) * 22, 0.42);
      scene.style.setProperty("--rain-shift", `${progress * -1500}px`);
      scene.style.setProperty("--rain-opacity", String(0.68 + Math.min(scrollEnergy * 0.72, 0.3)));
      if (endRef.current) {
        const finished = timeline >= SOLUTIONS.length - 0.01;
        endRef.current.style.opacity = finished ? "1" : "0";
        endRef.current.inert = !finished;
      }
    };

    const tick = (now: number) => {
      const delta = Math.min((now - previousTime) / 1000 || 1 / 60, 0.05);
      previousTime = now;
      current += (target - current) * (1 - Math.exp(-delta * 14));
      if (Math.abs(target - current) < 0.00005) current = target;
      paint(current);
      frame = current === target ? 0 : window.requestAnimationFrame(tick);
    };

    const onScroll = () => {
      if (staticLayout.matches) return;
      target = clamp(-section.getBoundingClientRect().top / Math.max(section.offsetHeight - scene.offsetHeight, 1));
      if (!frame && target !== current) {
        previousTime = performance.now();
        frame = window.requestAnimationFrame(tick);
      }
    };

    const configure = () => {
      window.cancelAnimationFrame(frame);
      frame = 0;
      section.dataset.enhanced = String(!staticLayout.matches);
      if (staticLayout.matches) {
        [toolkitRef.current, titleRef.current, sectionNoteRef.current].forEach((element) => element?.removeAttribute("style"));
        cardsRef.current.forEach((card) => {
          if (card) { card.removeAttribute("style"); card.inert = false; }
        });
        if (endRef.current) endRef.current.inert = true;
        return;
      }
      width = scene.clientWidth;
      distance = Math.min(width * (width < 700 ? 0.72 : 0.34), 650);
      target = clamp(-section.getBoundingClientRect().top / Math.max(section.offsetHeight - scene.offsetHeight, 1));
      current = target;
      paint(current);
    };

    configure();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", configure);
    staticLayout.addEventListener("change", configure);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", configure);
      staticLayout.removeEventListener("change", configure);
    };
  }, []);

  const goToCard = (index: number) => {
    const section = sectionRef.current;
    const scene = sceneRef.current;
    if (!section || !scene) return;
    const progress = (Math.max(0, Math.min(SOLUTIONS.length - 1, index)) + CARD_HOLD_TIMELINE) / SOLUTIONS.length;
    window.scrollTo({
      top: window.scrollY + section.getBoundingClientRect().top + progress * (section.offsetHeight - scene.offsetHeight),
      behavior: "smooth",
    });
  };

  return (
    <section id="solutions" ref={sectionRef} data-beta-scene="toolkit" className={styles.section} aria-labelledby="beta-solutions-title" style={{ "--card-count": SOLUTIONS.length } as CSSProperties}>
      <div ref={sceneRef} data-beta-viewport className={styles.scene}>
        <div className={styles.stars} aria-hidden="true" />
        <div className={styles.lightRain} aria-hidden="true">
          {Array.from({ length: 36 }, (_, index) => (
            <i
              className={styles.rainDrop}
              key={index}
              style={{
                "--rain-x": `${1 + ((index * 37) % 98)}%`,
                "--rain-y": `${-12 + ((index * 47) % 128)}%`,
                "--rain-height": `${110 + ((index * 29) % 170)}px`,
                "--rain-width": `${index % 5 === 0 ? 2 : 1}px`,
                "--drop-opacity": `${0.46 + ((index * 13) % 35) / 100}`,
              } as CSSProperties}
            />
          ))}
        </div>
        <header className={styles.heading}>
          <div>
            <p ref={toolkitRef} className={styles.eyebrow}><span /> THE ORBIQT TOOLKIT</p>
            <h2 ref={titleRef} id="beta-solutions-title" className="display">
              Every mission<span className="dot">.</span><br />
              Every decision<span className="dot">.</span>
            </h2>
          </div>
          <p ref={sectionNoteRef} className={styles.sectionNote}>Seven connected capabilities.<br />One clear operational picture.</p>
        </header>

        <div className={styles.stage}>
          <div className={styles.floor} aria-hidden="true" />
          <span className={`${styles.stackLabel} ${styles.stackLabelLeft}`} aria-hidden="true">EXPLORED</span>
          <span className={`${styles.stackLabel} ${styles.stackLabelRight}`} aria-hidden="true">UP NEXT</span>
          <div className={styles.deck}>
            {SOLUTIONS.map(({ title, body, icon: Icon, category, href }, index) => (
              <article className={styles.card} key={href} ref={(element) => { cardsRef.current[index] = element; }} aria-labelledby={`capability-${index}`}>
                <TiltedCard
                  className={styles.cardTilt}
                  containerHeight="100%"
                  containerWidth="100%"
                  imageHeight="100%"
                  imageWidth="100%"
                  rotateAmplitude={8}
                  scaleOnHover={1.035}
                  showMobileWarning={false}
                  showTooltip={false}
                  displayOverlayContent
                >
                  <div className={styles.cardSurface}>
                    <div className={styles.cardTop}><span>ORBIQT / CAPABILITIES</span><span className={styles.cardNumber}>{number(index)}</span></div>
                    <div className={styles.instrument} aria-hidden="true">
                      <div className={styles.orbitOne} /><div className={styles.orbitTwo} />
                      <span className={styles.instrumentLine} /><span className={styles.orbitDot} />
                      <Icon size={44} strokeWidth={1.15} />
                    </div>
                    <div className={styles.cardCopy}>
                      <span className={styles.category}>{category}</span>
                      <h3 id={`capability-${index}`}>{title}</h3>
                      <p>{body}</p>
                    </div>
                    <a className={styles.cardLink} href={href} aria-label={`Open ${title.toLowerCase()}`}><span>Open workspace</span><ArrowRight size={19} strokeWidth={1.5} /></a>
                  </div>
                </TiltedCard>
              </article>
            ))}
          </div>
          <div ref={endRef} className={styles.complete}>
            <span>07 / 07</span><p>One fleet.<br />A complete perspective.</p>
            <button type="button" onClick={() => goToCard(0)}>Explore again <ArrowRight size={16} /></button>
          </div>
        </div>

        <div className={styles.controls}>
          <span className={styles.scrollHint}><ArrowDown size={15} /> Scroll to explore</span>
          <nav aria-label="Choose a capability" className={styles.pagination}>
            <button type="button" onClick={() => goToCard(active - 1)} disabled={active === 0} aria-label="Previous capability"><ArrowLeft size={16} /></button>
            {SOLUTIONS.map(({ title }, index) => <button type="button" key={title} aria-label={`Show ${number(index)}: ${title}`} aria-current={active === index ? "step" : undefined} onClick={() => goToCard(index)}>{number(index)}</button>)}
            <button type="button" onClick={() => goToCard(active + 1)} disabled={active === SOLUTIONS.length - 1} aria-label="Next capability"><ArrowRight size={16} /></button>
          </nav>
          <span className={styles.counter}>{number(active)} <span>/ 07</span></span>
        </div>
        <div className={styles.progressTrack} aria-hidden="true"><div ref={progressRef} /></div>
      </div>
    </section>
  );
}
