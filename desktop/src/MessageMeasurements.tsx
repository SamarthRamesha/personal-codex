import type { InferenceMetrics } from './api';
import { InferenceStats } from './InferenceStats';

export function MessageMeasurements({value}:{value?:string}){
  if(!value)return null;
  let metrics:InferenceMetrics;
  try{metrics=JSON.parse(value);if(!metrics||typeof metrics!=='object'||Array.isArray(metrics))return null;}catch{return null;}
  return <details><summary>Inference measurements</summary><InferenceStats metrics={metrics}/></details>;
}
