import { useEffect, useRef } from "react";
import * as echarts from "echarts";

interface ChartProps {
  option: echarts.EChartsOption;
  height?: number;
}

export function Chart({ option, height = 240 }: ChartProps) {
  const ref = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "canvas" });
    chart.setOption(option, true);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [option]);

  return <div className="chart" ref={ref} style={{ height }} />;
}
