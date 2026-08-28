import styles from "./BetaTransitionLight.module.css";

export default function BetaTransitionLight() {
  return <canvas width={1} height={1} className={styles.light} data-beta-transition-light aria-hidden="true" />;
}
