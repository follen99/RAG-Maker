text = """**_sistema di raccolta porta a porta_**
Perché si è adottato il sistema di raccolta porta a porta?
Il sistema porta a porta.
Dove posso trovare le informazioni sulla corretta separazione dei rifiuti?
Insieme ai contenitori.
Domanda tre?
Possibile?
Risposta a tre...
"""
def split_qa(text):
    lines = text.split('\n')
    blocks = []
    current_block = []
    
    for line in lines:
        stripped = line.strip()
        is_question = stripped.endswith('?') 
        
        if is_question:
            last_was_question = len(current_block) > 0 and current_block[-1].strip().endswith('?')
            # Start new block if we hit a question, AND the last block already has an answer (is not just another question line)
            # Actually, a better check: does current_block contain ANY answer line? 
            # (a line that is not a question). If so, a new question means a new block.
            has_answer = any(not l.strip().endswith('?') and l.strip() != '' for l in current_block)
            # But wait, the section heading `**_sistema..._**` is not a question, so `has_answer` is true, causing next Q to start new block. Which is fine!
            if current_block and has_answer:
                # Except if current_block is JUST a heading, it might be orphaned.
                # Let's not over-engineer heading orphans for now, we just want QA pairs.
                blocks.append('\n'.join(current_block))
                current_block = [line]
            else:
                current_block.append(line)
        else:
            current_block.append(line)
            
    if current_block:
        blocks.append('\n'.join(current_block))
        
    return blocks

for b in split_qa(text):
    print("---")
    print(b)
