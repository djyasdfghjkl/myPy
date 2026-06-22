export interface SourceInfo {
  id: string
  name: string
  category: string
  count: number
}

export interface CollectionInfo {
  id: string
  name: string
  itemIds: string[]
  count: number
}

export interface AlbumItem {
  id: string
  sourceId: string
  sourceName: string
  category: string
  title: string
  summary: string
  tags: string[]
  detailUrl: string
  coverUrl: string
  imageCount: number
  publishedAt: string
}

export interface AlbumImage {
  url: string
  filename: string
}

export interface AlbumDetail extends AlbumItem {
  images: AlbumImage[]
}

export interface AlbumPage {
  items: AlbumItem[]
  page: number
  pageSize: number
  total: number
  hasMore: boolean
  albumTotal: number
  generatedAt: string
}

export interface BootstrapState {
  favorites: string[]
  collections: CollectionInfo[]
}

export interface BootstrapPayload {
  generatedAt: string
  albumTotal: number
  pageSize: number
  sources: SourceInfo[]
  categories: string[]
  state: BootstrapState
}

export interface AlbumQuery {
  page: number
  pageSize: number
  query: string
  sourceId: string
  category: string
  view: string
  collectionId: string
  sort: string
}

export interface DownloadItem {
  url: string
  filename: string
}
