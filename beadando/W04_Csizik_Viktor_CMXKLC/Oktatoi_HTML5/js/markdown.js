/* Offline Markdown subset for OmegaAI summaries. No CDN, no arbitrary HTML. */
(function (root) {
  'use strict';
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g,
    ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  function inline(text) {
    return escapeHtml(text)
      .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
      .replace(/`([^`\n]+)`/g, '<code>$1</code>')
      .replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
  }
  function splitRow(row) {
    const cells = [];
    let current = '', escaped = false;
    const body = row.trim().replace(/^\|/, '').replace(/\|$/, '');
    for (const ch of body) {
      if (escaped) { current += ch; escaped = false; }
      else if (ch === '\\') escaped = true;
      else if (ch === '|') { cells.push(current.trim()); current = ''; }
      else current += ch;
    }
    cells.push(current.trim());
    return cells;
  }
  const sectionNames = new Set(['ÖSSZEFOGLALÓ', 'RÉSZTVEVŐK / EMLÍTETT SZEMÉLYEK',
    'FŐ TÉMÁK', 'MEGHOZOTT DÖNTÉSEK', 'FELADATLISTA', 'NYITOTT KÉRDÉSEK',
    'KOCKÁZATOK / FIGYELMEZTETÉSEK', 'KÖVETKEZŐ LÉPÉSEK']);
  function normalize(markdown) {
    return String(markdown ?? '').replace(/\r\n?/g, '\n')
      .replace(/\\\./g, '.').replace(/&#x20;/gi, ' ')
      .split('\n').map((line,index) => {
        const value=line.trim();
        const unbold=value.replace(/^\*\*(.*?)\*\*$/, '$1').trim();
        if (index===0 && unbold==='MEGBESZÉLÉS ÖSSZEFOGLALÓ')return '# '+unbold;
        if (sectionNames.has(unbold))return '## '+unbold;
        const months=['január','február','március','április','május','június','július','augusztus','szeptember','október','november','december'];
        const date=/^(\d{4})\.\s+([a-záéíóöőúüű]+)\s+(\d{1,2})\.\s+(\d{2}:\d{2})$/.exec(value.toLocaleLowerCase('hu-HU'));
        if(date && months.includes(date[2]))return `${date[1]}.${String(months.indexOf(date[2])+1).padStart(2,'0')}.${date[3].padStart(2,'0')} ${date[4]}`;
        const iso=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})(?:.*)$/.exec(value);
        if(iso)return `${iso[1]}.${iso[2]}.${iso[3]} ${iso[4]}`;
        const cb=/^☐\s*(\d+[.)])\s*(.+)$/.exec(value);
        if(cb)return '- [ ] **'+cb[1]+'** '+cb[2];
        return line;
      }).join('\n');
  }
  function render(markdown) {
    const lines = normalize(markdown).split('\n');
    const output = [];
    let list = null, table = false, paragraph = [];
    const flushParagraph = () => {
      if (paragraph.length) { output.push('<p>' + inline(paragraph.join(' ')) + '</p>'); paragraph = []; }
    };
    const closeList = () => { if (list) { output.push('</' + list + '>'); list = null; } };
    const closeTable = () => { if (table) { output.push('</tbody></table>'); table = false; } };
    for (let i = 0; i < lines.length; ++i) {
      const text = lines[i].trim();
      if (!text) { flushParagraph(); closeList(); closeTable(); continue; }
      if (/^\|.*\|$/.test(text)) {
        const cells = splitRow(text);
        if (cells.every(cell => /^:?-{2,}:?$/.test(cell))) continue;
        flushParagraph(); closeList();
        if (!table) { output.push('<table><thead><tr>' + cells.map(c => '<th>' + inline(c) + '</th>').join('') + '</tr></thead><tbody>'); table = true; }
        else output.push('<tr>' + cells.map(c => '<td>' + inline(c) + '</td>').join('') + '</tr>');
        continue;
      }
      closeTable();
      const heading = /^(#{1,3})\s+(.+)$/.exec(text);
      if (heading) { flushParagraph(); closeList(); const level = heading[1].length; output.push('<h' + level + '>' + inline(heading[2]) + '</h' + level + '>'); continue; }
      if (/^-{3,}$/.test(text)) { flushParagraph(); closeList(); output.push('<hr>'); continue; }
      const checklist = /^[-*]\s+\[([ xX])\]\s+(.+)$/.exec(text);
      if (checklist) { flushParagraph(); if (list!=='ul') { closeList(); output.push('<ul>'); list='ul'; } output.push('<li class="summary-task"><span aria-hidden="true">' + (checklist[1] === ' ' ? '☐' : '☑') + '</span> ' + inline(checklist[2]) + '</li>'); continue; }
      const numbered = /^\d+[.)]\s+(.+)$/.exec(text);
      const bullet = /^[-*]\s+(.+)$/.exec(text);
      if (bullet || numbered) { flushParagraph(); const target=numbered?'ol':'ul'; if(list!==target){closeList();output.push('<'+target+'>');list=target;} output.push('<li>' + inline((bullet || numbered)[1]) + '</li>'); continue; }
      closeList(); paragraph.push(text);
    }
    flushParagraph(); closeList(); closeTable();
    return output.join('\n');
  }
  const api = Object.freeze({render,normalize});
  if (root) root.OmegaMarkdown = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : null);
