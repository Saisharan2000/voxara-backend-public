"""
Populate embeddings for knowledge nodes

Purpose: Generate FREE local embeddings using Sentence Transformers (384 dimensions)
No API key needed, runs locally, completely free!

Model: all-MiniLM-L6-v2 (384 dimensions)
- Fast: ~10ms per embedding on CPU
- Small: ~120MB model download (one-time)
- Private: Data never leaves your server
- Quality: Good for personal knowledge search

Usage:
    python scripts/populate_embeddings.py
    python scripts/populate_embeddings.py --batch-size 50 --max-nodes 100
"""

import os
import sys
import time
from typing import List, Dict
import argparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from core.database.connection import get_supabase_client

try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    print("❌ Error: sentence-transformers package not installed")
    print("Install: pip install sentence-transformers")
    sys.exit(1)


def get_embedding(text: str, model: SentenceTransformer) -> List[float]:
    """Generate embedding for text using Sentence Transformers (FREE, local)"""
    try:
        embedding = model.encode(text)
        return embedding.tolist()  # Convert numpy array to list
    except Exception as e:
        print(f"   ❌ Embedding error: {e}")
        return None


def populate_embeddings(batch_size: int = 50, max_nodes: int = None, dry_run: bool = False):
    """Populate embeddings for knowledge nodes"""
    
    print("🧠 Knowledge Node Embedding Population (FREE Local Model)")
    print("="*70)
    print()
    
    # Initialize Sentence Transformer model (no API key needed!)
    print("📥 Loading Sentence Transformer model (all-MiniLM-L6-v2)...")
    print("   First run: Downloads ~120MB model (one-time)")
    print("   Subsequent runs: Loads from cache (~1 second)")
    print()
    
    try:
        model = SentenceTransformer('all-MiniLM-L6-v2')
        print("✅ Model loaded successfully (384 dimensions)")
    except Exception as e:
        print(f"❌ Error loading model: {e}")
        return False
    
    supabase_client = get_supabase_client(use_service_role=True)
    
    print("✅ Supabase client initialized")
    print()
    print("💡 Benefits: FREE, private, fast, no API limits!")
    print()
    
    # Get nodes without embeddings
    print("📊 Fetching knowledge nodes without embeddings...")
    
    query = supabase_client.table('knowledge_nodes').select('id, title, content').is_('embedding', 'null')
    
    if max_nodes:
        query = query.limit(max_nodes)
    
    result = query.execute()
    nodes = result.data
    
    print(f"   Found {len(nodes)} nodes without embeddings")
    
    if len(nodes) == 0:
        print("✅ All knowledge nodes already have embeddings!")
        return True
    
    if dry_run:
        print("\n🔍 DRY RUN MODE - No embeddings will be generated")
        for i, node in enumerate(nodes[:5], 1):
            print(f"   {i}. {node['title'][:50] if node['title'] else '(no title)'}")
        if len(nodes) > 5:
            print(f"   ... and {len(nodes) - 5} more")
        return True
    
    print(f"\n🚀 Starting embedding generation (batch size: {batch_size})")
    print()
    
    successful = 0
    failed = 0
    
    for i in range(0, len(nodes), batch_size):
        batch = nodes[i:i + batch_size]
        batch_num = (i // batch_size) + 1
        total_batches = (len(nodes) + batch_size - 1) // batch_size
        
        print(f"📦 Batch {batch_num}/{total_batches} ({len(batch)} nodes)")
        print("-" * 70)
        
        for node in batch:
            node_id = node['id']
            title = node.get('title', '')
            content = node['content']
            
            # Combine title and content for embedding
            text_to_embed = f"{title}\n\n{content}" if title else content
            
            print(f"   Processing: {title[:40] if title else node_id[:8]}...", end=" ", flush=True)
            
            # Generate embedding (FREE, local - no API call!)
            embedding = get_embedding(text_to_embed, model)
            
            if embedding:
                # Update node with embedding
                try:
                    supabase_client.table('knowledge_nodes').update({
                        'embedding': embedding
                    }).eq('id', node_id).execute()
                    
                    print("✅")
                    successful += 1
                    
                except Exception as e:
                    print(f"❌ DB error: {e}")
                    failed += 1
            else:
                print("❌ Failed")
                failed += 1
            
            # No rate limiting needed (local model, no API!)
            # But small sleep to avoid overwhelming CPU
            time.sleep(0.01)
        
        print()
        print(f"   Batch complete: {successful}/{successful + failed} successful")
        print()
    
    # Summary
    print("="*70)
    print("📊 EMBEDDING POPULATION SUMMARY")
    print("="*70)
    print(f"   Total nodes processed: {len(nodes)}")
    print(f"   ✅ Successful: {successful}")
    print(f"   ❌ Failed: {failed}")
    print(f"   Success rate: {(successful / len(nodes) * 100):.1f}%")
    print()
    
    if failed > 0:
        print("⚠️  Some nodes failed. Check errors above and retry.")
        print()
    else:
        print("✅ All embeddings generated successfully!")
        print()
    
    # Verify embeddings
    print("🔍 Verifying embeddings in database...")
    remaining = supabase_client.table('knowledge_nodes').select('id').is_('embedding', 'null').execute()
    print(f"   Nodes still without embeddings: {len(remaining.data)}")
    
    if len(remaining.data) == 0:
        print("   ✅ All nodes now have embeddings!")
    
    print()
    return failed == 0


def main():
    parser = argparse.ArgumentParser(description='Populate embeddings for knowledge nodes')
    parser.add_argument('--batch-size', type=int, default=50, help='Number of nodes to process per batch (default: 50)')
    parser.add_argument('--max-nodes', type=int, help='Maximum number of nodes to process (for testing)')
    parser.add_argument('--dry-run', action='store_true', help='Show what would be done without generating embeddings')
    
    args = parser.parse_args()
    
    try:
        success = populate_embeddings(
            batch_size=args.batch_size,
            max_nodes=args.max_nodes,
            dry_run=args.dry_run
        )
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
