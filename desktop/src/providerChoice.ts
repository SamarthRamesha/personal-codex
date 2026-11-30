/** Which provider owns a model, so the model selector and the provider selector agree.
 *
 * Offline mode seeds one provider row per allowed local model, and the backend refuses a model the
 * conversation's provider does not own ("Switch models by selecting the corresponding offline
 * Ollama provider"). The composer offered both controls, so a model could be selected that could
 * never be sent. Selecting the owning provider keeps the two selects consistent.
 */
import type { Provider } from './api';

export function usableProviders(providers: Provider[]): Provider[] {
  return providers.filter(provider => provider.enabled && !provider.cloud_allowed && provider.kind !== 'respan-gateway');
}

export function providerForModel(providers: Provider[], model: string, current?: Provider): Provider | undefined {
  if (!model) return undefined;
  const choices=usableProviders(providers).filter(provider => provider.model === model);
  return choices.find(provider=>provider.kind===current?.kind && provider.endpoint===current?.endpoint)||choices[0];
}

export function providerLabel(provider:Provider):string {
  if(provider.kind==='jarvis')return `JARVIS · light chat · ${provider.model}`;
  if(provider.kind==='ollama'&&provider.endpoint==='http://127.0.0.1:11434'){
    const purpose=provider.model.includes('coder')?'coding':provider.model==='qwen3.5:9b'?'study & conversation':'local model';
    return `Mac · ${purpose} · ${provider.model}`;
  }
  return `${provider.kind} · ${provider.model}`;
}

export function peerStatusLabel(status:string):string {
  return ({available:'JARVIS ready · light chat',connecting:'Connecting JARVIS…',offline:'JARVIS offline · Mac ready',
    paused:'JARVIS paused · Mac ready',disabled:'JARVIS auto-connect off',unconfigured:'JARVIS not configured',manual:'JARVIS manual connection'} as Record<string,string>)[status]||'Mac ready';
}
