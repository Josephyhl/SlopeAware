import { Segmented } from "./ui";

export type Engine = "ml" | "physics";

export default function EngineSwitch({ engine, onEngine }: { engine: Engine; onEngine: (e: Engine) => void }) {
  return (
    <Segmented
      label="Analysis model"
      stretch
      size="md"
      value={engine}
      onChange={onEngine}
      options={[
        { value: "ml", label: "ML model" },
        {
          value: "physics",
          label: (
            <>
              Physics simulator <span className="rounded-full bg-amber-50 px-1.5 text-[10px] font-medium text-amber-800 ring-1 ring-amber-200">Experimental</span>
            </>
          ),
        },
      ]}
    />
  );
}
