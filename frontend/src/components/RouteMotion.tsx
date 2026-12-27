import { useEffect, useRef, type ReactNode } from "react";
import { AnimatePresence, motion, useIsPresent, useReducedMotion } from "motion/react";
import { useLocation, useNavigationType } from "react-router-dom";

function PageFrame({ children, onEnter }: { children: ReactNode; onEnter: (frame: HTMLDivElement) => void }) {
  const reduce = useReducedMotion();
  const present = useIsPresent();
  const frame = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (present && frame.current) onEnter(frame.current);
  }, [onEnter, present]);
  return (
    <motion.div
      ref={frame}
      inert={!present}
      initial={reduce ? false : { opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={reduce ? undefined : { opacity: 0, y: -4 }}
      transition={{ duration: reduce ? 0 : 0.16, ease: "easeOut" }}
    >
      {children}
    </motion.div>
  );
}

export function RouteMotion({ children }: { children: (location: ReturnType<typeof useLocation>) => ReactNode }) {
  const location = useLocation();
  const navigation = useNavigationType();
  const enteredPath = useRef(location.pathname);
  function focusPage(frame: HTMLDivElement) {
    if (enteredPath.current === location.pathname) return;
    enteredPath.current = location.pathname;
    const target = frame.querySelector<HTMLElement>("h1") ?? frame;
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
    if (navigation !== "POP" && window.scrollY) window.scrollTo({ top: 0, behavior: "instant" });
  }
  return (
    <AnimatePresence initial={false} mode="wait">
      <PageFrame key={location.pathname} onEnter={focusPage}>{children(location)}</PageFrame>
    </AnimatePresence>
  );
}
