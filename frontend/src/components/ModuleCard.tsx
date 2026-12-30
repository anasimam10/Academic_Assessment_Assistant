import type { ModulePlaceholder } from "@/lib/types";

interface ModuleCardProps {
  module: ModulePlaceholder;
  index: number;
  onOpen?: (moduleId: string) => void;
}

export function ModuleCard({ module, onOpen }: ModuleCardProps) {
  const isActive = module.status === "active";

  return (
    <div className="flex flex-col justify-between rounded-md border border-border bg-surface p-5">
      <div>
        <h3 className="font-serif text-lg font-semibold text-charcoal">
          {module.title}
        </h3>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          {module.description}
        </p>
      </div>
      <div className="mt-4 border-t border-border pt-3 text-xs">
        {isActive && onOpen ? (
          <button
            type="button"
            onClick={() => onOpen(module.id)}
            className="font-medium text-accent hover:underline"
          >
            Open →
          </button>
        ) : (
          <span className="text-muted">Unavailable</span>
        )}
      </div>
    </div>
  );
}
