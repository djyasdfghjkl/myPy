import { http } from '@kit.NetworkKit'
import type common from '@ohos.app.ability.common'
import {
  AlbumDetail,
  AlbumImage,
  AlbumItem,
  AlbumPage,
  AlbumQuery,
  BootstrapPayload,
  CollectionInfo,
  DownloadItem,
  SourceInfo
} from '../model/Models'

interface SourceSpec {
  id: string
  name: string
  category: string
  kind: string
  baseUrl: string
  referer: string
  detailMode: string
  listUrls: string[]
}

interface AlbumRuntime extends AlbumItem {
  referer: string
  remoteCover: string
  imagesRaw: string[]
}

interface IndexSnapshot {
  generatedAt: string
  albumTotal: number
  albums: AlbumRuntime[]
  albumMap: Map<string, AlbumRuntime>
  sources: SourceInfo[]
  categories: string[]
  expiresAt: number
}

interface StoredState {
  favorites: string[]
  collections: CollectionInfo[]
}

export class QingTouService {
  private static instance?: QingTouService
  private readonly userAgent: string =
    'Mozilla/5.0 (Linux; HarmonyOS) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36'
  private readonly pageSize: number = 24
  private readonly maxPageSize: number = 120
  private readonly maxDetailImages: number = 80
  private readonly indexTtlMs: number = 2 * 60 * 60 * 1000
  private readonly detailTtlMs: number = 30 * 60 * 1000
  private readonly detailCache: Map<string, { expiresAt: number; detail: AlbumDetail }> = new Map()
  private memoryIndex?: IndexSnapshot
  private downloadedFiles: string[] = []
  private appContext?: common.UIAbilityContext

  static getInstance(): QingTouService {
    if (!QingTouService.instance) {
      QingTouService.instance = new QingTouService()
    }
    return QingTouService.instance
  }

  attachContext(context: common.UIAbilityContext): void {
    this.appContext = context
  }

  async bootstrap(refresh: boolean = false): Promise<BootstrapPayload> {
    const index = await this.getIndex(refresh)
    const state = this.readState(index)
    return {
      generatedAt: index.generatedAt,
      albumTotal: index.albumTotal,
      pageSize: this.pageSize,
      sources: index.sources,
      categories: index.categories,
      state: {
        favorites: state.favorites,
        collections: state.collections
      }
    }
  }

  async albums(query: AlbumQuery): Promise<AlbumPage> {
    const index = await this.getIndex(false)
    const state = this.readState(index)
    const filtered = this.filterAlbums(index, state, query)
    const page = Math.max(1, query.page)
    const pageSize = Math.max(1, Math.min(query.pageSize, this.maxPageSize))
    const fromIndex = (page - 1) * pageSize
    const toIndex = Math.min(filtered.length, fromIndex + pageSize)
    const items = fromIndex >= filtered.length ? [] : filtered.slice(fromIndex, toIndex)
    return {
      items: items.map(item => this.serializeAlbum(item)),
      page,
      pageSize,
      total: filtered.length,
      hasMore: toIndex < filtered.length,
      albumTotal: index.albumTotal,
      generatedAt: index.generatedAt
    }
  }

  async albumDetail(albumId: string): Promise<AlbumDetail> {
    const cached = this.detailCache.get(albumId)
    if (cached && cached.expiresAt > Date.now()) {
      return cached.detail
    }

    const index = await this.getIndex(false)
    const base = index.albumMap.get(albumId)
    if (!base) {
      throw new Error('未找到相册')
    }

    let detailRuntime: AlbumRuntime = base
    if (base.imagesRaw.length === 0) {
      const source = this.buildSources().find(item => item.id === base.sourceId)
      if (!source) {
        throw new Error('未找到来源')
      }
      const html = await this.fetchText(base.detailUrl, source.referer)
      detailRuntime = this.parseDetailPage(base.detailUrl, html, source, base)
    }

    const detail = this.serializeDetail(detailRuntime)
    this.detailCache.set(albumId, {
      expiresAt: Date.now() + this.detailTtlMs,
      detail
    })
    return detail
  }

  toggleFavorite(albumId: string): StoredState {
    const index = this.memoryIndex
    if (!index || !index.albumMap.has(albumId)) {
      throw new Error('未找到相册')
    }
    const state = this.readRawState()
    const next = new Set(state.favorites)
    if (next.has(albumId)) {
      next.delete(albumId)
    } else {
      next.add(albumId)
    }
    state.favorites = Array.from(next)
    this.writeRawState(state)
    return this.readState(index)
  }

  createCollection(name: string): StoredState {
    const safeName = this.cleanText(name)
    if (safeName.length < 2) {
      throw new Error('分类名称至少 2 个字')
    }
    const state = this.readRawState()
    state.collections.unshift({
      id: `collection-${this.hashValue(`${safeName}-${Date.now()}`).slice(0, 8)}`,
      name: safeName,
      itemIds: [],
      count: 0
    })
    this.writeRawState(state)
    return this.readState(this.memoryIndex)
  }

  renameCollection(collectionId: string, name: string): StoredState {
    const safeName = this.cleanText(name)
    if (safeName.length < 2) {
      throw new Error('分类名称至少 2 个字')
    }
    const state = this.readRawState()
    const target = state.collections.find(item => item.id === collectionId)
    if (!target) {
      throw new Error('分类不存在')
    }
    target.name = safeName
    this.writeRawState(state)
    return this.readState(this.memoryIndex)
  }

  deleteCollection(collectionId: string): StoredState {
    const state = this.readRawState()
    state.collections = state.collections.filter(item => item.id !== collectionId)
    this.writeRawState(state)
    return this.readState(this.memoryIndex)
  }

  toggleCollectionItem(collectionId: string, albumId: string): StoredState {
    const state = this.readRawState()
    const target = state.collections.find(item => item.id === collectionId)
    if (!target) {
      throw new Error('分类不存在')
    }
    const current = new Set(target.itemIds)
    if (current.has(albumId)) {
      current.delete(albumId)
    } else {
      current.add(albumId)
    }
    target.itemIds = Array.from(current)
    this.writeRawState(state)
    return this.readState(this.memoryIndex)
  }

  async downloadImages(
    items: DownloadItem[],
    onProgress?: (done: number, total: number) => void
  ): Promise<string[]> {
    if (items.length === 0) {
      return []
    }

    const context = this.appContext
    if (!context) {
      throw new Error('应用上下文还未初始化')
    }

    this.downloadedFiles = []
    const fileKit = await import('@kit.CoreFileKit')
    const fs = fileKit.fileIo
    const targetDir = `${context.filesDir}/downloads`
    try {
      fs.mkdirSync(targetDir)
    } catch (_) {}

    let done = 0
    for (const item of items) {
      const bytes = await this.fetchBytes(item.url, this.resolveReferer(item.url))
      const filePath = `${targetDir}/${this.sanitizeFilename(item.filename)}`
      const file = fs.openSync(filePath, fileKit.OpenMode.CREATE | fileKit.OpenMode.READ_WRITE)
      fs.writeSync(file.fd, bytes)
      fs.closeSync(file)
      this.downloadedFiles.push(filePath)
      done += 1
      if (onProgress) {
        onProgress(done, items.length)
      }
    }
    return [...this.downloadedFiles]
  }

  getDownloadedFiles(): string[] {
    return [...this.downloadedFiles]
  }

  private async getIndex(forceRefresh: boolean): Promise<IndexSnapshot> {
    if (!forceRefresh && this.memoryIndex && this.memoryIndex.expiresAt > Date.now()) {
      return this.memoryIndex
    }

    const sources = this.buildSources()
    const allAlbums: AlbumRuntime[] = []
    for (const source of sources) {
      for (const url of source.listUrls) {
        try {
          const html = await this.fetchText(url, source.referer)
          if (source.kind === 'board') {
            allAlbums.push(this.parseBoardPage(url, html, source))
          } else {
            allAlbums.push(...this.parseListingPage(url, html, source))
          }
        } catch (_) {}
      }
    }

    const merged = this.mergeAlbums(allAlbums)
    const sourceStats = sources.map(source => {
      return {
        id: source.id,
        name: source.name,
        category: source.category,
        count: merged.filter(item => item.sourceId === source.id).length
      }
    })

    const snapshot: IndexSnapshot = {
      generatedAt: this.formatNow(),
      albumTotal: merged.length,
      albums: merged,
      albumMap: new Map(merged.map(item => [item.id, item])),
      sources: sourceStats,
      categories: Array.from(new Set(merged.map(item => item.category))).sort(),
      expiresAt: Date.now() + this.indexTtlMs
    }
    this.memoryIndex = snapshot
    return snapshot
  }

  private filterAlbums(index: IndexSnapshot, state: StoredState, query: AlbumQuery): AlbumRuntime[] {
    const normalizedQuery = query.query.trim().toLowerCase()
    const targetCollection = state.collections.find(item => item.id === query.collectionId)
    const filtered = index.albums.filter(item => {
      if (query.sourceId !== 'all' && item.sourceId !== query.sourceId) {
        return false
      }
      if (query.category !== 'all' && item.category !== query.category) {
        return false
      }
      if (query.view === 'favorites' && !state.favorites.includes(item.id)) {
        return false
      }
      if (query.view === 'collection' && (!targetCollection || !targetCollection.itemIds.includes(item.id))) {
        return false
      }
      if (!normalizedQuery) {
        return true
      }
      const haystack = `${item.title} ${item.summary} ${item.sourceName} ${item.category} ${item.tags.join(' ')}`
        .toLowerCase()
      return haystack.includes(normalizedQuery)
    })

    if (query.sort === 'title') {
      filtered.sort((a, b) => a.title.localeCompare(b.title, 'zh-Hans-CN'))
    } else if (query.sort === 'source') {
      filtered.sort((a, b) => `${a.sourceName}-${a.title}`.localeCompare(`${b.sourceName}-${b.title}`, 'zh-Hans-CN'))
    } else {
      filtered.sort((a, b) => `${b.publishedAt}-${b.title}`.localeCompare(`${a.publishedAt}-${a.title}`, 'zh-Hans-CN'))
    }
    return filtered
  }

  private readState(index?: IndexSnapshot): StoredState {
    const raw = this.readRawState()
    if (!index) {
      return raw
    }
    const validIds = new Set(index.albums.map(item => item.id))
    return {
      favorites: raw.favorites.filter(item => validIds.has(item)),
      collections: raw.collections.map(item => {
        const itemIds = item.itemIds.filter(id => validIds.has(id))
        return {
          ...item,
          itemIds,
          count: itemIds.length
        }
      })
    }
  }

  private readRawState(): StoredState {
    const favoritesText = (AppStorage.Get('qt_favorites') as string) ?? '[]'
    const collectionsText = (AppStorage.Get('qt_collections') as string) ?? '[]'
    let favorites: string[] = []
    let collections: CollectionInfo[] = []
    try {
      favorites = JSON.parse(favoritesText)
    } catch (_) {}
    try {
      collections = JSON.parse(collectionsText)
    } catch (_) {}
    return {
      favorites: Array.isArray(favorites) ? favorites : [],
      collections: Array.isArray(collections) ? collections : []
    }
  }

  private writeRawState(state: StoredState): void {
    AppStorage.SetOrCreate('qt_favorites', JSON.stringify(state.favorites))
    AppStorage.SetOrCreate('qt_collections', JSON.stringify(state.collections))
  }

  private serializeAlbum(album: AlbumRuntime): AlbumItem {
    return {
      id: album.id,
      sourceId: album.sourceId,
      sourceName: album.sourceName,
      category: album.category,
      title: album.title,
      summary: album.summary,
      tags: [...album.tags],
      detailUrl: album.detailUrl,
      coverUrl: album.remoteCover,
      imageCount: album.imageCount,
      publishedAt: album.publishedAt
    }
  }

  private serializeDetail(album: AlbumRuntime): AlbumDetail {
    const images: AlbumImage[] = album.imagesRaw.map((url: string, index: number) => {
      return {
        url,
        filename: `${album.title}-${index + 1}${this.guessExtension(url)}`
      }
    })
    return {
      ...this.serializeAlbum(album),
      images
    }
  }

  private buildSources(): SourceSpec[] {
    const tuxiangyanPaths: string[] = [
      '/touxiang/qinglv/',
      '/touxiang/qinglv/zuihuo/',
      '/touxiang/qinglv/haokan/',
      '/touxiang/qinglv/zhenren/',
      '/touxiang/qinglv/douyin/',
      '/touxiang/qinglv/shouhui/',
      '/touxiang/qinglv/duyiwuer/',
      '/touxiang/qinglv/beiying/',
      '/touxiang/qinglv/chaozhuai/',
      '/touxiang/qinglv/weimei/',
      '/touxiang/qinglv/xiaoqingxin/',
      '/touxiang/qinglv/feizhuliu/',
      '/touxiang/qinglv/keai/',
      '/touxiang/qinglv/oumei/',
      '/touxiang/qinglv/heibai/',
      '/touxiang/qinglv/daizi/',
      '/touxiang/qinglv/gaoxiao/',
      '/touxiang/qinglv/gufeng/',
      '/touxiang/qinglv/yinanyinv/',
      '/touxiang/qinglv/mengwa/',
      '/touxiang/qinglv/gexing/'
    ]

    return [
      {
        id: 'itouxiang',
        name: '爱头像',
        category: '情侣头像',
        kind: 'album_site',
        baseUrl: 'https://www.itouxiang.com',
        referer: 'https://www.itouxiang.com/',
        detailMode: 'itouxiang',
        listUrls: ['https://www.itouxiang.com/touxiang/qinglv/'].concat(
          Array.from({ length: 17 }, (_, index: number) => `https://www.itouxiang.com/touxiang/qinglv/list_${index + 2}.html`)
        )
      },
      {
        id: 'tp52',
        name: '52图片网',
        category: '情侣头像',
        kind: 'album_site',
        baseUrl: 'https://www.52tp.cn',
        referer: 'https://www.52tp.cn/',
        detailMode: 'tp52',
        listUrls: ['https://www.52tp.cn/touxiang/qinglv/'].concat(
          Array.from({ length: 13 }, (_, index: number) => `https://www.52tp.cn/touxiang/qinglv/list_${index + 2}.html`)
        )
      },
      {
        id: 'tuxiangyan',
        name: '头像研',
        category: '情侣头像',
        kind: 'album_site',
        baseUrl: 'https://www.tuxiangyan.com',
        referer: 'https://www.tuxiangyan.com/',
        detailMode: 'tuxiangyan',
        listUrls: tuxiangyanPaths.map((path: string) => `https://www.tuxiangyan.com${path}`)
      },
      {
        id: 'duitang',
        name: '堆糖专辑',
        category: '情侣专辑',
        kind: 'board',
        baseUrl: 'https://www.duitang.com',
        referer: 'https://www.duitang.com/',
        detailMode: 'board',
        listUrls: ['https://www.duitang.com/album/?id=83107393']
      },
      {
        id: 'huaban',
        name: '花瓣画板',
        category: '情侣专辑',
        kind: 'board',
        baseUrl: 'https://huaban.com',
        referer: 'https://huaban.com/',
        detailMode: 'board',
        listUrls: ['https://huaban.com/boards/95408126']
      }
    ]
  }

  private async fetchText(url: string, referer: string): Promise<string> {
    const client = http.createHttp()
    try {
      const response = await client.request(url, {
        method: http.RequestMethod.GET,
        expectDataType: http.HttpDataType.STRING,
        header: {
          'User-Agent': this.userAgent,
          'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
          'Referer': referer
        },
        connectTimeout: 12000,
        readTimeout: 18000
      })
      return typeof response.result === 'string' ? response.result : ''
    } finally {
      client.destroy()
    }
  }

  private async fetchBytes(url: string, referer: string): Promise<ArrayBuffer> {
    const client = http.createHttp()
    try {
      const response = await client.request(url, {
        method: http.RequestMethod.GET,
        expectDataType: http.HttpDataType.ARRAY_BUFFER,
        header: {
          'User-Agent': this.userAgent,
          'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
          'Referer': referer
        },
        connectTimeout: 12000,
        readTimeout: 18000
      })
      return response.result as ArrayBuffer
    } finally {
      client.destroy()
    }
  }

  private parseListingPage(pageUrl: string, html: string, source: SourceSpec): AlbumRuntime[] {
    const results: AlbumRuntime[] = []
    const seen: Set<string> = new Set()
    const anchorPattern = /<a\b[^>]*href=["']([^"']*\/touxiang\/\d+\.html)["'][^>]*>[\s\S]{0,1200}?<\/a>/gi
    let match: RegExpExecArray | null = anchorPattern.exec(html)
    while (match) {
      const anchorHtml = match[0]
      const detailUrl = this.absoluteUrl(pageUrl, match[1])
      if (!seen.has(detailUrl)) {
        seen.add(detailUrl)
        const title = this.cleanText(
          this.matchFirst(anchorHtml, /title=["']([^"']+)["']/i) ||
          this.matchFirst(anchorHtml, /alt=["']([^"']+)["']/i) ||
          this.stripHtml(anchorHtml)
        )
        if (title.length >= 4) {
          const cover = this.extractImageUrl(anchorHtml, pageUrl)
          results.push({
            id: this.makeAlbumId(source.id, detailUrl),
            sourceId: source.id,
            sourceName: source.name,
            category: source.category,
            title,
            summary: '',
            tags: this.dedupeStrings(['情头', source.name]),
            detailUrl,
            coverUrl: cover,
            imageCount: 0,
            publishedAt: this.extractDate(anchorHtml),
            referer: source.referer,
            remoteCover: cover,
            imagesRaw: []
          })
        }
      }
      match = anchorPattern.exec(html)
    }
    return results
  }

  private parseBoardPage(pageUrl: string, html: string, source: SourceSpec): AlbumRuntime {
    const title = this.cleanText(
      this.matchFirst(html, /<h1[^>]*>([\s\S]*?)<\/h1>/i) ||
      this.matchFirst(html, /<title[^>]*>([\s\S]*?)<\/title>/i) ||
      source.name
    )
    const images = this.extractAllImageUrls(html, pageUrl).slice(0, 120)
    return {
      id: this.makeAlbumId(source.id, pageUrl),
      sourceId: source.id,
      sourceName: source.name,
      category: source.category,
      title,
      summary: this.cleanupSummary(
        this.cleanText(this.matchMeta(html, 'description') || this.matchMeta(html, 'og:description') || ''),
        title
      ),
      tags: this.dedupeStrings(['情头', '专辑', source.name, title]).slice(0, 8),
      detailUrl: pageUrl,
      coverUrl: images[0] ?? '',
      imageCount: images.length,
      publishedAt: this.extractDate(html),
      referer: source.referer,
      remoteCover: images[0] ?? '',
      imagesRaw: images
    }
  }

  private parseDetailPage(
    pageUrl: string,
    html: string,
    source: SourceSpec,
    base: AlbumRuntime
  ): AlbumRuntime {
    if (source.kind === 'board') {
      return this.parseBoardPage(pageUrl, html, source)
    }

    const title = this.cleanText(
      this.matchFirst(html, /<h1[^>]*>([\s\S]*?)<\/h1>/i) ||
      this.matchMeta(html, 'og:title') ||
      this.matchFirst(html, /<title[^>]*>([\s\S]*?)<\/title>/i) ||
      base.title
    )

    let images = this.extractAllImageUrls(html, pageUrl)
    if (source.detailMode === 'tuxiangyan') {
      images = images.filter((url: string) => url.includes('img.tuxiangyan.com/uploads/allimg/'))
    }
    images = images.slice(0, this.maxDetailImages)

    return {
      ...base,
      title,
      summary: this.cleanupSummary(
        this.cleanText(this.matchMeta(html, 'description') || this.matchMeta(html, 'og:description') || ''),
        title
      ),
      tags: this.dedupeStrings(
        ['情头', source.name].concat(this.matchAllText(html, /<a\b[^>]*href=["'][^"']*(?:qinglv|tag)[^"']*["'][^>]*>([\s\S]*?)<\/a>/gi))
      ).slice(0, 10),
      imageCount: images.length,
      coverUrl: images[0] ?? base.coverUrl,
      remoteCover: images[0] ?? base.remoteCover,
      publishedAt: this.extractDate(html) || base.publishedAt,
      imagesRaw: images
    }
  }

  private mergeAlbums(albums: AlbumRuntime[]): AlbumRuntime[] {
    const merged: Map<string, AlbumRuntime> = new Map()
    albums.forEach((item: AlbumRuntime) => {
      const current = merged.get(item.id)
      if (!current) {
        merged.set(item.id, item)
        return
      }
      merged.set(item.id, {
        ...current,
        summary: current.summary || item.summary,
        coverUrl: current.coverUrl || item.coverUrl,
        remoteCover: current.remoteCover || item.remoteCover,
        publishedAt: current.publishedAt || item.publishedAt,
        tags: this.dedupeStrings(current.tags.concat(item.tags))
      })
    })
    return Array.from(merged.values()).sort((a: AlbumRuntime, b: AlbumRuntime) => {
      return `${b.publishedAt}-${b.title}`.localeCompare(`${a.publishedAt}-${a.title}`, 'zh-Hans-CN')
    })
  }

  private extractAllImageUrls(html: string, pageUrl: string): string[] {
    const urls: string[] = []
    const pattern = /(?:data-original|data-src|src)=["']([^"']+)["']/gi
    let match: RegExpExecArray | null = pattern.exec(html)
    while (match) {
      const url = this.absoluteUrl(pageUrl, match[1])
      if (this.usableImage(url)) {
        urls.push(url)
      }
      match = pattern.exec(html)
    }
    return this.dedupeStrings(urls)
  }

  private extractImageUrl(block: string, pageUrl: string): string {
    const raw = this.matchFirst(block, /(?:data-original|data-src|src)=["']([^"']+)["']/i)
    const url = this.absoluteUrl(pageUrl, raw)
    return this.usableImage(url) ? url : ''
  }

  private matchFirst(html: string, pattern: RegExp): string {
    const match = html.match(pattern)
    if (!match || match.length < 2) {
      return ''
    }
    return this.decodeHtml(this.stripHtml(match[1]))
  }

  private matchMeta(html: string, key: string): string {
    return this.matchFirst(html, new RegExp(`<meta[^>]+(?:name|property)=["']${key}["'][^>]+content=["']([^"']+)["'][^>]*>`, 'i'))
  }

  private matchAllText(html: string, pattern: RegExp): string[] {
    const values: string[] = []
    let match: RegExpExecArray | null = pattern.exec(html)
    while (match) {
      if (match[1]) {
        values.push(this.decodeHtml(this.stripHtml(match[1])))
      }
      match = pattern.exec(html)
    }
    return values
  }

  private absoluteUrl(baseUrl: string, value: string): string {
    if (!value) {
      return ''
    }
    if (value.startsWith('//')) {
      return `https:${value}`
    }
    try {
      return new URL(value, baseUrl).toString()
    } catch (_) {
      return value
    }
  }

  private stripHtml(value: string): string {
    return value.replace(/<[^>]+>/g, ' ')
  }

  private decodeHtml(value: string): string {
    return value
      .replace(/&nbsp;/g, ' ')
      .replace(/&amp;/g, '&')
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
  }

  private cleanText(value: string): string {
    return value.replace(/\s+/g, ' ').trim().replace(/^[\s|_\-]+|[\s|_\-]+$/g, '')
  }

  private dedupeStrings(values: string[]): string[] {
    const result: string[] = []
    const seen: Set<string> = new Set()
    values.forEach((value: string) => {
      const cleaned = this.cleanText(value)
      if (!cleaned || seen.has(cleaned)) {
        return
      }
      seen.add(cleaned)
      result.push(cleaned)
    })
    return result
  }

  private cleanupSummary(summary: string, title: string): string {
    const cleaned = this.cleanText(summary)
    if (!cleaned) {
      return ''
    }
    return this.normalizeText(cleaned) === this.normalizeText(title) ? '' : cleaned
  }

  private normalizeText(value: string): string {
    return this.cleanText(value).replace(/\s+/g, '').toLowerCase()
  }

  private extractDate(text: string): string {
    const match = text.match(/(20\d{2}[-./年]\d{1,2}[-./月]\d{1,2})/)
    if (!match) {
      return ''
    }
    return match[1].replace(/年/g, '-').replace(/月/g, '-').replace(/日/g, '')
  }

  private usableImage(url: string): boolean {
    if (!url) {
      return false
    }
    const lowered = url.toLowerCase()
    if (lowered.startsWith('data:')) {
      return false
    }
    if (['logo', 'avatar', 'icon', 'sprite', 'lazy.gif', 'placeholder'].some(item => lowered.includes(item))) {
      return false
    }
    if (['img.itouxiang.com', 'img.tuxiangyan.com', 'hbimg.huabanimg.com'].some(item => lowered.includes(item))) {
      return true
    }
    return /\.(jpg|jpeg|png|webp|gif|bmp)(?:$|\?)/i.test(lowered)
  }

  private guessExtension(url: string): string {
    const match = url.toLowerCase().match(/\.(jpg|jpeg|png|webp|gif|bmp)(?:$|\?)/)
    return match ? `.${match[1]}` : '.jpg'
  }

  private sanitizeFilename(value: string): string {
    return value.replace(/[\\/:*?"<>|]/g, '_')
  }

  private formatNow(): string {
    const now = new Date()
    const parts = [
      now.getFullYear(),
      `${now.getMonth() + 1}`.padStart(2, '0'),
      `${now.getDate()}`.padStart(2, '0')
    ]
    const time = [
      `${now.getHours()}`.padStart(2, '0'),
      `${now.getMinutes()}`.padStart(2, '0'),
      `${now.getSeconds()}`.padStart(2, '0')
    ]
    return `${parts.join('-')} ${time.join(':')}`
  }

  private hashValue(value: string): string {
    let hash = 0
    for (let index = 0; index < value.length; index++) {
      hash = (hash << 5) - hash + value.charCodeAt(index)
      hash |= 0
    }
    return Math.abs(hash).toString(16)
  }

  private makeAlbumId(sourceId: string, detailUrl: string): string {
    return `${sourceId}-${this.hashValue(`${sourceId}:${detailUrl}`)}`
  }

  private resolveReferer(url: string): string {
    const source = this.buildSources().find(item => url.startsWith(item.baseUrl))
    return source?.referer ?? 'https://www.itouxiang.com/'
  }
}
