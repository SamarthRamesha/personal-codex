import { renderToStaticMarkup } from 'react-dom/server';
import { expect, test } from 'vitest';
import { ChatMarkdown } from './ChatMarkdown';
import katex from 'katex';

test('the math renderer ignores inherited trust instead of enabling external links',()=>{
  const options=Object.assign(Object.create({trust:true}),{throwOnError:false});
  const html=katex.renderToString(String.raw`\href{https://synthetic.invalid}{test}`,options);
  expect(html).not.toContain('href="https://synthetic.invalid"');
});

test('study answers render tables and math without loading links or remote images', () => {
  const text = '| Quantity | Formula |\n| --- | --- |\n| Delay | $d/v$ |\n\n[Source](https://example.com/)\n\n![Remote](https://example.com/test.png)';
  const html = renderToStaticMarkup(<ChatMarkdown text={text} streaming={false}/>);
  expect(html).toContain('<table>');
  expect(html).toContain('class="katex"');
  expect(html).not.toContain('https://example.com');
});

test('unfinished streamed math stays readable until the answer is saved', () => {
  const html = renderToStaticMarkup(<ChatMarkdown text={'Delay is $d/'} streaming/>);
  expect(html).toContain('Delay is $d/');
  expect(html).toContain('aria-label="Generating"');
  expect(html).not.toContain('katex');
});
