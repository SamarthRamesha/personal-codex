import {describe,it,expect} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {JarvisConnection} from './JarvisConnection';
import {MessageMeasurements} from './MessageMeasurements';

describe('private server controls',()=>{
  it('requires an explicit destination, inference credential and sharing consent',()=>{
    const html=renderToStaticMarkup(<JarvisConnection refresh={async()=>{}}/>);
    expect(html).toContain('type="password"');
    expect(html).toContain('Allow selected conversations and attached study excerpts');
    expect(html).toContain('disabled="">Connect JARVIS');
    expect(html).toContain('Your chats stay in this Mac profile');
  });
  it('tolerates old or damaged saved measurement fields',()=>{
    for(const value of [undefined,'broken','null','[]']){
      expect(renderToStaticMarkup(<MessageMeasurements value={value}/>)).toBe('');
    }
    const html=renderToStaticMarkup(<MessageMeasurements value={JSON.stringify({client_duration_ms:1234,first_text_ms:200,provider_reported:{output_tokens:12,tokens_per_second:6}})}/>);
    expect(html).toContain('1.23 s');expect(html).toContain('6.00 tokens/s');
  });
});
