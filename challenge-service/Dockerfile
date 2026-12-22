FROM golang:1.26 AS build
WORKDIR /src
COPY challenge-service/go.mod challenge-service/go.sum ./
RUN go mod download
COPY challenge-service/ ./
COPY challenge-service/web ./web
RUN CGO_ENABLED=0 go build -trimpath -o /out/challenge-service . \
 && mkdir -p /out/state

FROM gcr.io/distroless/static-debian12
WORKDIR /app
COPY --from=build /out/challenge-service /app/challenge-service
# State directory for SQLite and the signing key. Created in the build stage
# because the runtime image has no shell to mkdir with.
COPY --from=build --chown=nonroot:nonroot /out/state /app/state
USER nonroot:nonroot
EXPOSE 8090
ENTRYPOINT ["/app/challenge-service"]
