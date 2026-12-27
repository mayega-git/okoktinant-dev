/** Intervalle qui se met en pause quand l’onglet est masqué. */
export function pollWhileVisible(tick: () => void, ms: number): () => void {
  let timer: ReturnType<typeof setInterval> | undefined;
  const start = () => {
    if (timer || document.hidden) return;
    timer = setInterval(tick, ms);
  };
  const stop = () => {
    if (!timer) return;
    clearInterval(timer);
    timer = undefined;
  };
  const onVis = () => {
    if (document.hidden) stop();
    else {
      tick();
      start();
    }
  };
  document.addEventListener('visibilitychange', onVis);
  start();
  return () => {
    stop();
    document.removeEventListener('visibilitychange', onVis);
  };
}
