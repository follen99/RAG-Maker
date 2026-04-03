"""
Site map management module.

This module is responsible for building, serializing, and deserializing site maps.
It also handles URL selection and filtering for interactive crawling.
"""

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import List, Optional
from datetime import datetime
from urllib.parse import urlparse


@dataclass
class SiteNode:
    """Represents a node in the site tree hierarchy."""
    url: str
    depth: int
    children: List['SiteNode'] = field(default_factory=list)
    selected: bool = True  # default: incluso nel crawl


def build_tree(urls: List[str], base_url: str) -> SiteNode:
    """
    Build a hierarchical tree from a flat list of URLs.
    
    Args:
        urls: List of URLs (already sorted by depth)
        base_url: The base URL of the site
        
    Returns:
        SiteNode: Root node of the tree
    """
    # Parse the base URL to get the path prefix
    base_parsed = urlparse(base_url)
    base_path = base_parsed.path.rstrip('/') if base_parsed.path else ''
    
    # Create root node
    root = SiteNode(url=base_url, depth=0, selected=True)
    
    # Map of path -> node for quick lookup
    path_to_node = {base_path if base_path else '/': root}
    
    for url in urls:
        parsed = urlparse(url)
        current_path = parsed.path.rstrip('/') if parsed.path else '/'
        
        # Skip if already in tree (avoid duplicates)
        if current_path in path_to_node:
            continue
        
        # Find the parent node (longest path prefix that exists)
        parent_path = None
        for existing_path in sorted(path_to_node.keys(), key=len, reverse=True):
            if current_path.startswith(existing_path) and existing_path != current_path:
                parent_path = existing_path
                break
        
        if parent_path is None:
            parent_path = base_path if base_path else '/'
        
        parent_node = path_to_node.get(parent_path, root)
        
        # Calculate depth
        depth = current_path.count('/') - (base_path.count('/') if base_path else 0)
        
        # Create new node
        new_node = SiteNode(url=url, depth=max(1, depth), selected=True)
        parent_node.children.append(new_node)
        path_to_node[current_path] = new_node
    
    return root


def save_site_map(root: SiteNode, path: str) -> None:
    """
    Serialize the site tree to XML.
    
    Args:
        root: Root node of the tree
        path: File path where to save the XML
    """
    root_elem = _node_to_xml(root)
    root_elem.set('generated', datetime.now().isoformat())
    
    tree = ET.ElementTree(root_elem)
    tree.write(path, encoding='utf-8', xml_declaration=True)


def _node_to_xml(node: SiteNode, tag_name: str = 'site-map') -> ET.Element:
    """Convert a SiteNode to an XML Element (recursive)."""
    elem = ET.Element(tag_name if tag_name == 'site-map' else 'page')
    
    if tag_name == 'site-map':
        # Root element
        elem.set('base-url', node.url)
    else:
        elem.set('url', node.url)
        elem.set('depth', str(node.depth))
    
    # Always save selected="true" in XML (selection lives in memory only)
    elem.set('selected', 'true')
    
    # Recursively add children
    for child in node.children:
        child_elem = _node_to_xml(child, 'page')
        elem.append(child_elem)
    
    return elem


def load_site_map(path: str) -> Optional[SiteNode]:
    """
    Deserialize a site tree from XML.
    
    Args:
        path: File path to load the XML from
        
    Returns:
        SiteNode: Root node of the tree, or None if file doesn't exist
    """
    try:
        tree = ET.parse(path)
        root_elem = tree.getroot()
        return _xml_to_node(root_elem, is_root=True)
    except FileNotFoundError:
        return None


def _xml_to_node(elem: ET.Element, is_root: bool = False) -> SiteNode:
    """Convert an XML Element to a SiteNode (recursive)."""
    if is_root:
        # Root element (site-map tag)
        base_url = elem.get('base-url', '')
        node = SiteNode(url=base_url, depth=0, selected=True)
    else:
        # Page element
        url = elem.get('url', '')
        depth = int(elem.get('depth', '0'))
        node = SiteNode(url=url, depth=depth, selected=True)
    
    # Recursively add children
    for child_elem in elem.findall('page'):
        child_node = _xml_to_node(child_elem, is_root=False)
        node.children.append(child_node)
    
    return node


def get_selected_urls(root: SiteNode) -> List[str]:
    """
    Collect all URLs with selected=True via DFS traversal.
    
    Args:
        root: Root node of the tree
        
    Returns:
        List[str]: List of selected URLs
    """
    selected = []
    
    def dfs(node: SiteNode):
        if node.selected and node.depth > 0:  # Skip root node
            selected.append(node.url)
        for child in node.children:
            dfs(child)
    
    for child in root.children:
        dfs(child)
    
    return selected
