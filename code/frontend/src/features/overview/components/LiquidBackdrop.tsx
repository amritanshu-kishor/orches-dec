export function LiquidBackdrop() {
  return (
    <div className="liquid-backdrop" aria-hidden="true">
      <svg viewBox="0 0 1440 920" preserveAspectRatio="none">
        <defs>
          <linearGradient id="ov-film" x1="0" x2=".14" y1="0" y2="1">
            <stop stopColor="var(--glint)" />
            <stop offset=".075" stopColor="var(--wave)" stopOpacity=".85" />
            <stop offset=".44" stopColor="var(--wave)" stopOpacity=".08" />
            <stop offset=".75" stopColor="var(--glint)" stopOpacity=".18" />
            <stop offset="1" stopColor="var(--wave)" stopOpacity=".65" />
          </linearGradient>
          <linearGradient id="ov-rim">
            <stop stopColor="var(--wave)" stopOpacity="0" />
            <stop offset=".43" stopColor="var(--glint)" stopOpacity=".14" />
            <stop offset=".78" stopColor="var(--glint)" />
            <stop offset="1" stopColor="var(--wave)" stopOpacity=".1" />
          </linearGradient>
        </defs>
        <g fill="url(#ov-film)" stroke="url(#ov-rim)" strokeWidth="1.5">
          <path d="M-300 450 C220 1140 630 425 905 243 S1290 430 1740 -210 L1740 60 C1250 560 1050 90 753 470 S50 970 -300 505Z" />
          <path d="M-300 630 C260 224 620 790 1000 413 S1230 20 1740 148 L1740 340 C1290 -130 1280 470 1020 530 S215 307 -300 835Z" />
          <path d="M-300 1100 C175 1000 440 290 900 540 S1300 750 1740 180 L1740 600 C1260 964 1060 499 738 540 S190 1170 -300 1100Z" />
        </g>
      </svg>
    </div>
  );
}
