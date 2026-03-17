import re
with open("/home/follen/Desktop/test-scraperv2/rag_pipeline/steps/step2_extract/semantic_chunker.py", "r") as f:
    content = f.read()

new_split_qa = """    def _split_qa(self, text: str) -> List[str]:
        \"\"\"Identifica blocchi Domanda-Risposta (Q&A) e previene che vengano divisi a metà.\"\"\"
        lines = text.split('\\n')
        blocks = []
        current_block = []
        
        for line in lines:
            stripped = line.strip()
            is_question = stripped.endswith('?') 
            
            if is_question:
                # Se abbiamo già iniziato a costruire una risposta nel blocco corrente
                has_answer = any(not l.strip().endswith('?') and l.strip() != '' for l in current_block)
                if current_block and has_answer:
                    blocks.append('\\n'.join(current_block))
                    current_block = [line]
                else:
                    current_block.append(line)
            else:
                current_block.append(line)
                
        if current_block:
            blocks.append('\\n'.join(current_block))
            
        return blocks

    def _split_section"""

content = content.replace("    def _split_section", new_split_qa)

split_section_replacement = """    def _split_section(self, heading: str, body: str) -> List[Tuple[str, str]]:
        \"\"\"Suddivide una singola sezione ricorsivamente per rispettare max_tokens.\"\"\"
        separators = ["\\n\\n", "\\n", ". ", " ", ""]
        
        def _recursive_split(text: str, seps: List[str]) -> List[str]:"""

split_section_new = """    def _split_section(self, heading: str, body: str) -> List[Tuple[str, str]]:
        \"\"\"Suddivide una singola sezione ricorsivamente per rispettare max_tokens.\"\"\"
        qa_blocks = self._split_qa(body)
        separators = ["\\n\\n", "\\n", ". ", " ", ""]
        
        def _recursive_split(text: str, seps: List[str]) -> List[str]:"""

content = content.replace(split_section_replacement, split_section_new)

# Update recursive split loop at the end of _split_section
loop_old = """        final_chunks: List[Tuple[str, str]] = []
        for c in _recursive_split(body.strip(), separators):
            if c.strip():
                final_chunks.append((heading, c.strip()))"""

loop_new = """        final_chunks: List[Tuple[str, str]] = []
        for block in qa_blocks:
            for c in _recursive_split(block.strip(), separators):
                if c.strip():
                    final_chunks.append((heading, c.strip()))"""

content = content.replace(loop_old, loop_new)

# Update _merge_small_chunks
merge_old = """        for heading, text in chunks[1:]:
            tok = _token_count(text)
            if buffer_tokens < self.min_tokens:
                # Aggiunge al buffer corrente"""
merge_new = """        for heading, text in chunks[1:]:
            tok = _token_count(text)
            
            # Non uniamo se il buffer corrente risulta essere un blocco di Q&A "isolabile"
            is_qa = any(l.strip().endswith('?') for l in buffer_text.split('\\n'))
            
            if buffer_tokens < self.min_tokens and not (is_qa and buffer_tokens > 30):
                # Aggiunge al buffer corrente"""
content = content.replace(merge_old, merge_new)

with open("/home/follen/Desktop/test-scraperv2/rag_pipeline/steps/step2_extract/semantic_chunker.py", "w") as f:
    f.write(content)

