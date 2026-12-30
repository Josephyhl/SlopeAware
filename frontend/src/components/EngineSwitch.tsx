import type { Engine } from "../services/types";
import { Segmented } from "./ui";

export default function EngineSwitch({ engine, onEngine }: { engine: Engine; onEngine: (e: Engine) => void }) {
  return (
    <Segmented
      label="Analysis model"
      stretch
      size="md"
      value={engine}
      onChange={onEngine}
      options={[
        { value: "physics", label: "Physics simulator" },
        { value: "ml", label: "ML model v1.0", title: "Trained to imitate an earlier version of the simulator" },
      ]}
    />
  );
}
