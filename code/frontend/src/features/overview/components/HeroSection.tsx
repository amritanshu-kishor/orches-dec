import { Link } from "react-router-dom";
import { ArrowRight, ArrowUpRight } from "lucide-react";

export function HeroSection() {
  return (
    <section className="overview-intro relative z-10 mx-auto flex max-w-[1440px] flex-col justify-center px-4 md:px-8">
      <h2 className="text-balance font-medium leading-[1.04] tracking-tight">
        Decide where the next <span>campaign dollar goes.</span>
      </h2>
      <p className="mt-4 max-w-lg text-[15px] leading-relaxed text-text-secondary">
        Compare placements, check constraints and review the evidence behind
        each allocation.
      </p>
      <div className="mt-6 flex flex-wrap items-center gap-3 text-[13px] font-medium">
        <Link to="/processing" className="glass primary-action">
          Process campaigns <ArrowRight size={16} />
        </Link>
        <Link to="/campaigns" className="glass">
          Explore archive <ArrowUpRight size={16} />
        </Link>
      </div>
    </section>
  );
}
