import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen max-w-md items-center p-6">
      <Card className="w-full">
        <CardHeader>
          <CardTitle>Map prototyper</CardTitle>
          <CardDescription>Sketch a shooter map, see it in 3D, let bots playtest it.</CardDescription>
        </CardHeader>
        <CardContent>
          <Button disabled>New map (coming soon)</Button>
        </CardContent>
      </Card>
    </main>
  );
}
